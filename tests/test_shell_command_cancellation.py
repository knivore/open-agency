import asyncio
import json
import os
import platform
import shlex
import signal
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.api.context import create_test_api_context
from app.domain import Execution, ExecutionStatus, GoalDefinition, GoalStatus
from app.runtime.native.errors import ExecutionCancelledError, ToolExecutionError
from app.tools.cli_discovery import list_builtin_tool_definitions
from app.tools.executors.base import ToolExecutionContext
from app.tools.executors.shell_command import ShellCommandToolExecutor
from app.tools.file_read_evidence import reviewed_file_read, reviewed_read_path
from app.tools.registry import ToolRegistry
from app.tools.runtime.executor import ToolRuntimeExecutor


class ShellModeTests(unittest.TestCase):
    def test_standard_command_uses_configured_workspace_only_with_default_path_policy(self):
        tool = next(tool for tool in list_builtin_tool_definitions() if tool.id == "agency.command.run")
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory).resolve()
            workspace = parent / "repo"
            workspace.mkdir()
            with patch.dict(os.environ, {"AGENCY_BACKEND_WORKSPACE": str(workspace)}):
                self.assertEqual(ShellCommandToolExecutor.resolve_cwd(workspace, tool), workspace)
                with self.assertRaisesRegex(ToolExecutionError, "outside the tool's allowed paths"):
                    ShellCommandToolExecutor.resolve_cwd(parent, tool)
                restricted = tool.model_copy(update={
                    "security": tool.security.model_copy(update={"allowed_paths": [str(Path.cwd())]}),
                })
                with self.assertRaisesRegex(ToolExecutionError, "outside the tool's allowed paths"):
                    ShellCommandToolExecutor.resolve_cwd(workspace, restricted)

    def test_binary_output_diagnostics_cannot_stand_in_for_file_contents(self):
        from subprocess import CompletedProcess
        from time import perf_counter

        executor = ShellCommandToolExecutor()
        terminal = executor._terminal_receipt("cat booking", "bash", "bash", Path("/tmp"))

        def receipt(stdout, stderr=b""):
            return executor._completed_result(
                CompletedProcess(["cat", "booking"], 0, stdout, stderr), terminal, perf_counter(),
                ToolExecutionContext(execution_id="binary"),
            )

        for stream, stdout, stderr, expected in (
            ("stdout", b"\x00booking", b"existing warning", ""),
            ("stderr", b"real line\n", b"\x00warning", "real line"),
            ("stdout", b"\xff", b"\x00warning", ""),
        ):
            with self.subTest(stream=stream, stdout=stdout):
                result = receipt(stdout, stderr)
                self.assertEqual(result["status"], "ok")
                self.assertIsNone(reviewed_read_path(result))
                self.assertEqual(result["stdout"], expected)
                self.assertIn(f"binary {stream}", result["stderr"])
                self.assertIn(f"binary {stream}", result["output_text"])
                if stderr == b"existing warning":
                    self.assertIn("existing warning", result["stderr"])

        # The diagnostic is valid evidence if it really came from the file.
        text = receipt(b"\x00")["stderr"]
        self.assertTrue(text)
        self.assertEqual(reviewed_file_read(receipt(text.encode()))[1], text)

    def test_powershell_executable_suffix_is_not_part_of_the_shell_mode(self):
        executor = ShellCommandToolExecutor()
        with patch("app.tools.executors.shell_command.shutil.which", return_value="/shells/pwsh.exe"):
            executable, shell = executor._resolve_shell("powershell")
        self.assertEqual(executor._build_shell_invocation(executable, shell, "Write-Output 'ready'"),
                         ["/shells/pwsh.exe", "-NoLogo", "-NonInteractive", "-Command", "Write-Output 'ready'"])

    def test_missing_shell_returns_a_mode_error_before_launch(self):
        tool = next(tool for tool in list_builtin_tool_definitions() if tool.id == "agency.command.run")
        with patch("app.tools.executors.shell_command.shutil.which", return_value=None), \
             patch("app.tools.executors.shell_command.subprocess.run") as spawn:
            with self.assertRaisesRegex(ToolExecutionError, "Shell mode 'zsh' is unavailable.*mode='auto'"):
                ShellCommandToolExecutor().execute(tool, {"mode": "zsh", "command": "pwd"},
                                                  ToolExecutionContext(execution_id="missing-shell"))
            spawn.assert_not_called()


class TerminalHostTests(unittest.IsolatedAsyncioTestCase):
    async def test_preview_coverage_is_measured_before_normalizing_blank_lines(self):
        from app.services.conversations.core import _terminal_result_has_calculation_values

        with tempfile.TemporaryDirectory(prefix="agency-preview-") as directory:
            tool = next(t for t in list_builtin_tool_definitions() if t.id == "agency.command.run")
            tool = tool.model_copy(update={"security": tool.security.model_copy(update={"allowed_paths": [directory]})})
            path = Path(directory) / "two words.csv"
            mode, command = (("powershell", "Get-Content -LiteralPath 'two words.csv' -TotalCount 3")
                             if os.name == "nt" else ("bash", "head -n 3 'two words.csv'"))
            for suffix in (b"", b"Elm,7\n", b"\nPine,3\n"):
                with self.subTest(suffix=suffix):
                    path.write_bytes(b"team,score\nOak,1\n" + suffix)
                    result = await ShellCommandToolExecutor().aexecute(
                        tool, {"mode": mode, "command": command, "cwd": directory},
                        ToolExecutionContext(execution_id="preview"),
                    )
                    self.assertEqual(result["exit_code"], 0, result["stderr"])
                    self.assertEqual(result["file_coverage"], "line limit reached" if suffix else "entire file")
                    self.assertEqual(reviewed_read_path(result), None if suffix else path.resolve().as_posix())
                    self.assertEqual(_terminal_result_has_calculation_values(result), not suffix)
                    self.assertFalse(_terminal_result_has_calculation_values(result, require_computation=True))

    def test_preview_needs_complete_receipt_and_one_literal_path(self):
        receipt = {"exit_code": 0, "file_coverage": "entire file", "stdout": "row\nvalue"}
        for shell, command in (("bash", "head -- 'one file'"), ("sh", "tail -n3 'one file'"),
                               ("pwsh", "Get-Content -LiteralPath 'one file' -Tail 3"),
                               ("powershell", "Get-Content -TotalCount 3 -LiteralPath 'one file'")):
            with self.subTest(command=command):
                result = dict(receipt, command=command, shell=shell)
                self.assertEqual(reviewed_read_path(result), "one file")
                for change in ({"exit_code": 1}, {"truncated": True}, {"stderr": "error"}, {"shell": "cmd"},
                               {"file_coverage": None}, {"stdout": "row\n" * 10}, {"stdout": ""}):
                    self.assertIsNone(reviewed_file_read({**result, **change}))
        quoted = "Get-Content -LiteralPath 'one -TotalCount 7 file'"
        self.assertEqual(reviewed_read_path(dict(receipt, command=quoted)), "one -TotalCount 7 file")
        for command in ("head *.csv", "head -n 2 a.csv", "tail $x", "head a b", "tail a | head",
                        "Get-Content $name -Head 3",
                        "Get-Content -LiteralPath a -Tail 3; echo a"):
            with self.subTest(command=command):
                self.assertIsNone(reviewed_file_read(dict(receipt, command=command)))

    def test_powershell_file_lists_are_not_one_reviewed_source(self):
        receipt = dict(exit_code=0, stdout="first\nsecond", shell="pwsh", file_coverage="entire file")
        for command in ("Get-Content -LiteralPath a.csv,b.csv", "cat a.csv,b.csv",
                        "Get-Content -LiteralPath a.csv,b.csv -TotalCount 3",
                        "Get-Content -Tail 3 -LiteralPath a.csv,b.csv"):
            with self.subTest(command=command):
                self.assertIsNone(reviewed_file_read(dict(receipt, command=command)))
                quoted = command.replace("a.csv,b.csv", "'a.csv,b.csv'")
                self.assertEqual(reviewed_read_path(dict(receipt, command=quoted)), "a.csv,b.csv")
        self.assertEqual(reviewed_read_path(dict(receipt, command="cat a.csv,b.csv", shell="bash")), "a.csv,b.csv")

    async def test_host_shell_composes_file_operations_and_pipeline(self):
        with tempfile.TemporaryDirectory(prefix="agency-terminal-") as directory:
            root = Path(directory)
            tool = next(t for t in list_builtin_tool_definitions() if t.id == "agency.command.run")
            tool = tool.model_copy(update={"security": tool.security.model_copy(update={"allowed_paths": [directory]})})
            if os.name == "nt":
                mode = "powershell"
                command = "Set-Content -LiteralPath result.txt -Value alpha,beta; Get-Content result.txt | Select-String beta"
            else:
                mode = "bash"
                command = "printf '%s\\n' alpha beta > result.txt && cat result.txt | grep beta"
            result = await ShellCommandToolExecutor().aexecute(
                tool, {"mode": mode, "command": command, "cwd": directory, "timeout_seconds": 20},
                ToolExecutionContext(execution_id="terminal-host-smoke"),
            )
            self.assertEqual(result["exit_code"], 0, result["stderr"])
            self.assertEqual(result["host_os"], platform.system())
            self.assertEqual(Path(result["cwd"]), root.resolve())
            self.assertIn(result["shell"], {"powershell", "pwsh"} if os.name == "nt" else {"bash"})
            self.assertIn("beta", result["stdout"])
            self.assertEqual((root / "result.txt").read_text().splitlines(), ["alpha", "beta"])


@unittest.skipIf(os.name == "nt", "Real process-tree integration uses the Linux backend runtime")
class ShellCommandCancellationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        tool = next(t for t in list_builtin_tool_definitions() if t.id == "agency.command.run")
        self.tool = tool.model_copy(
            update={"security": tool.security.model_copy(update={"allowed_paths": [str(self.root)]})})
        self.context = ToolExecutionContext(execution_id="shell-trial")
        self.executor = ShellCommandToolExecutor()
        self.processes = []
        self.real_spawn = asyncio.create_subprocess_exec

    async def asyncTearDown(self):
        # Only owned new-session processes started by these fixtures are killed.
        for process in self.processes:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            await asyncio.wait_for(process.wait(), timeout=3)
        self.temp.cleanup()

    async def spawn(self, *args, **kwargs):
        process = await self.real_spawn(*args, **kwargs)
        self.processes.append(process)
        return process

    def command(self):
        late = str(self.root / "late.txt")
        ready = str(self.root / "ready.json")
        script = self.root / "owned_trial.py"
        child = "import time; from pathlib import Path; time.sleep(3); Path(" + repr(
            late) + ").write_text('late'); time.sleep(30)"
        script.write_text("import subprocess, sys, os, json, time\nfrom pathlib import Path\n"
                          + "child=subprocess.Popen([sys.executable, '-c', " + repr(child) + "])\n"
                          + "Path(" + repr(ready) + ").write_text(json.dumps([os.getpid(), child.pid]))\n"
                          + "print('ready-output', flush=True)\ntime.sleep(30)\n")
        return {"command": shlex.quote(sys.executable) + " " + shlex.quote(str(script)), "mode": "sh",
                "cwd": str(self.root)}

    async def ready(self, task):
        path = self.root / "ready.json"
        async with asyncio.timeout(4):
            while not path.exists():
                if task.done():
                    await task
                    self.fail("Command exited before readiness")
                await asyncio.sleep(0.02)
        return json.loads(path.read_text())

    def assert_not_running(self, pid):
        stat = Path(f"/proc/{pid}/stat")
        if stat.exists():
            # Container PID 1 may not promptly reap an orphan; a zombie cannot
            # execute the delayed write and is distinct from a live process.
            self.assertEqual(stat.read_text().split(') ', 1)[1].split()[0], "Z")

    async def test_registry_cancellation_keeps_loop_responsive_and_kills_descendants(self):
        registry = ToolRegistry()
        with patch("app.tools.executors.shell_command.asyncio.create_subprocess_exec", new=self.spawn):
            task = asyncio.create_task(registry.execute(self.tool, self.command(), execution_id="shell-trial"))
            pids = await self.ready(task)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await asyncio.wait_for(task, timeout=3)
        for pid in pids:
            self.assert_not_running(pid)
        await asyncio.sleep(3.1)
        self.assertFalse((self.root / "late.txt").exists())

    async def test_timeout_kills_descendants_and_preserves_partial_output(self):
        with patch("app.tools.executors.shell_command.asyncio.create_subprocess_exec", new=self.spawn):
            task = asyncio.create_task(
                self.executor.aexecute(self.tool, {**self.command(), "timeout_seconds": 1}, self.context))
            pids = await self.ready(task)
            result = await asyncio.wait_for(task, timeout=4)
        self.assertEqual(result["exit_code"], 124)
        self.assertEqual(result["host_os"], platform.system())
        self.assertEqual(Path(result["cwd"]), self.root.resolve())
        self.assertEqual(result["shell"], "sh")
        self.assertIn("ready-output", result["stdout"])
        for pid in pids:
            self.assert_not_running(pid)
        await asyncio.sleep(3.1)
        self.assertFalse((self.root / "late.txt").exists())

    async def test_persisted_stop_terminates_command_without_task_cancellation(self):
        api = create_test_api_context()
        execution = Execution(id="run", workflow_id="workflow", runtime_adapter_id="native", created_by="owner",
                              status=ExecutionStatus.RUNNING)
        await api.execution_store.save_execution(execution)
        self.context = ToolExecutionContext(execution_id="run", workflow_id="workflow",
                                            execution_store=api.execution_store)
        with patch("app.tools.executors.shell_command.asyncio.create_subprocess_exec", new=self.spawn):
            task = asyncio.create_task(self.executor.aexecute(self.tool, self.command(), self.context))
            pids = await self.ready(task)
            await api.execution_store.save_execution(
                execution.model_copy(update={"status": ExecutionStatus.CANCELLING}))
            with self.assertRaisesRegex(ExecutionCancelledError, "stopped"):
                await asyncio.wait_for(task, timeout=3)
        for pid in pids:
            self.assert_not_running(pid)

    async def test_goal_pause_terminates_running_command(self):
        api = create_test_api_context()
        goal = await api.goal_repo.create(
            GoalDefinition(objective="Fixture", owner_actor="owner", status=GoalStatus.ACTIVE))
        execution = Execution(id="run", workflow_id="workflow", runtime_adapter_id="native", created_by="owner",
                              goal_id=goal.id, status=ExecutionStatus.RUNNING)
        await api.execution_store.save_execution(execution)
        self.context = ToolExecutionContext(execution_id="run", workflow_id="workflow",
                                            execution_store=api.execution_store,
                                            api_tool_runtime_executor=ToolRuntimeExecutor(context=api))
        with patch("app.tools.executors.shell_command.asyncio.create_subprocess_exec", new=self.spawn):
            task = asyncio.create_task(self.executor.aexecute(self.tool, self.command(), self.context))
            pids = await self.ready(task)
            await api.goal_repo.update(goal.id, {"status": GoalStatus.PAUSED.value})
            with self.assertRaisesRegex(ToolExecutionError, "goal was stopped"):
                await asyncio.wait_for(task, timeout=3)
        for pid in pids:
            self.assert_not_running(pid)

    async def test_stopped_source_and_policy_denial_never_spawn(self):
        api = create_test_api_context()
        await api.execution_store.save_execution(
            Execution(id="run", workflow_id="workflow", runtime_adapter_id="native", status=ExecutionStatus.CANCELLED))
        context = ToolExecutionContext(execution_id="run", workflow_id="workflow", execution_store=api.execution_store)
        with patch("app.tools.executors.shell_command.asyncio.create_subprocess_exec") as spawn:
            with self.assertRaisesRegex(ExecutionCancelledError, "stopped"):
                await self.executor.aexecute(self.tool, self.command(), context)
            with self.assertRaisesRegex(ToolExecutionError, "requires requires_approval"):
                await self.executor.aexecute(self.tool.model_copy(
                    update={"security": self.tool.security.model_copy(update={"requires_approval": False})}),
                                             self.command(), self.context)
            spawn.assert_not_called()

    async def test_cancellation_during_spawn_recovers_and_kills_owned_process(self):
        spawned, release = asyncio.Event(), asyncio.Event()

        async def slow_spawn(*args, **kwargs):
            process = await self.spawn(*args, **kwargs)
            spawned.set()
            await release.wait()
            return process

        with patch("app.tools.executors.shell_command.asyncio.create_subprocess_exec", new=slow_spawn):
            task = asyncio.create_task(self.executor.aexecute(self.tool, self.command(), self.context))
            await asyncio.wait_for(spawned.wait(), timeout=3)
            task.cancel()
            release.set()
            with self.assertRaises(asyncio.CancelledError):
                await asyncio.wait_for(task, timeout=3)
        self.assertIsNotNone(self.processes[0].returncode)

    async def test_repeated_cancellation_waits_for_owned_cleanup(self):
        started, release = asyncio.Event(), asyncio.Event()
        terminate = self.executor._terminate_process_tree

        async def delayed_cleanup(process):
            started.set()
            await release.wait()
            await terminate(process)

        with patch("app.tools.executors.shell_command.asyncio.create_subprocess_exec", new=self.spawn), patch.object(
                ShellCommandToolExecutor, "_terminate_process_tree", new=staticmethod(delayed_cleanup)):
            task = asyncio.create_task(self.executor.aexecute(self.tool, self.command(), self.context))
            pids = await self.ready(task)
            task.cancel()
            await asyncio.wait_for(started.wait(), timeout=3)
            task.cancel()
            await asyncio.sleep(0)
            self.assertFalse(task.done())
            release.set()
            with self.assertRaises(asyncio.CancelledError):
                await asyncio.wait_for(task, timeout=3)
        for pid in pids:
            self.assert_not_running(pid)

    async def test_conversation_stop_service_terminates_real_shell_work(self):
        from app.domain import Conversation, ConversationMessage, ConversationMessageType, ConversationRole
        from app.services.conversation_turn_control import ConversationTurnStopped, run_stoppable, stop_turn
        api = create_test_api_context()
        await api.conversation_repo.create(Conversation(id="chat", created_by_user_id="owner"))
        origin = await api.conversation_message_repo.create(ConversationMessage(conversation_id="chat",
                                                                                role=ConversationRole.USER,
                                                                                message_type=ConversationMessageType.USER_TEXT,
                                                                                plain_text="Fixture command"))
        registry = ToolRegistry()
        args = self.command()

        async def command_operation():
            return await registry.execute(self.tool, args, execution_id="conversation-command")

        with patch("app.tools.executors.shell_command.asyncio.create_subprocess_exec", new=self.spawn):
            task = asyncio.create_task(run_stoppable(api, "chat", "turn:" + origin.id, command_operation))
            pids = await self.ready(task)
            stopped = await stop_turn(api, conversation_id="chat", origin_message_id=origin.id)
            self.assertEqual(stopped["status"], "stop_requested")
            with self.assertRaises(ConversationTurnStopped):
                await asyncio.wait_for(task, timeout=3)
        for pid in pids:
            self.assert_not_running(pid)

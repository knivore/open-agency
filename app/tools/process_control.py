"""Standard-library process ownership helpers shared by command executors.

Termination is bounded and targets a new POSIX session or Windows PID tree.
Detached/reparented children and backend hard-kill recovery need separate control.
"""
import asyncio
import os
import signal
import subprocess


def shell_process_options():
    return {"start_new_session": True} if os.name != "nt" else {
        "creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}


async def terminate_shell_process_tree(process):
    if os.name == "nt":
        # Windows has no POSIX process groups. taskkill follows descendants
        # of this owned PID; no process-name based termination is used.
        killer = await asyncio.create_subprocess_exec("taskkill", "/PID", str(process.pid), "/T", "/F",
                                                      stdout=asyncio.subprocess.DEVNULL,
                                                      stderr=asyncio.subprocess.DEVNULL,
                                                      creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            await asyncio.wait_for(killer.wait(), timeout=3)
        except asyncio.TimeoutError:
            killer.kill()
            await killer.wait()
    else:
        try:
            # Kill the owned session group even if its shell already exited
            # while a descendant retained the stdout/stderr pipe handles.
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if process.returncode is None:
        try:
            process.kill()
        except ProcessLookupError:
            pass
    await asyncio.wait_for(process.wait(), timeout=3)


async def await_process_cleanup(operation):
    """Finish recovering/cleaning an owned handle despite repeated Stop signals.

    Only use after cancellation, never to suppress ordinary work cancellation.
    The process termination operation has its own bounded waits.
    """
    task = asyncio.ensure_future(operation)
    while True:
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            if task.done():
                return task.result()

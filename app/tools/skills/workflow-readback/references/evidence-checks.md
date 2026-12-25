# Evidence for a native workflow

Use the full workflow payload to define what a successful task must prove. Keep the reader's grants scoped to the requested work. A report that only copies results can run without tools.

## Verify a source

For an exact observation, declare string properties in the reader's output schema. Map each to a top-level string key from the same tool result. Use the tool's documented success status. This example pairs a page title with its final URL in the reader's task metadata.

```json
{
  "required_tool_ids": ["agency.browser.open"],
  "required_tool_success_statuses": {"agency.browser.open": ["ok"]},
  "required_tool_evidence": {
    "tool_id": "agency.browser.open",
    "fields": {"answer": "title", "source": "final_url"}
  }
}
```

The reader chooses the relevant page. Check that the page answers the question. A match proves the values appeared together. It cannot establish relevance, freshness or the truth of an inference.

For a complete file read, require `agency.command.run` and use `required_terminal_read_evidence` with `path_field` and `content_field` from the output schema. Set `input_path_field` to the task input holding the absolute path when a particular file is required.

## Verify the report

Add the reader's task ID to the report's `depends_on_task_ids`. Declare the copied fields in the report's output schema. In the report's task metadata, map each field back to the reader.

```json
{
  "required_dependency_evidence": [
    {"field": "answer", "dependency_task_id": "read", "source_field": "answer"},
    {"field": "source", "dependency_task_id": "read", "source_field": "source"}
  ]
}
```

The default match is exact. Use `"match": "contains"` to include a literal passage in a longer briefing. Keep interpretation separate from copied fields. If the evidence is unavailable, report the gap and leave the task incomplete.

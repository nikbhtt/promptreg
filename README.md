# promptreg

Versioned prompt templates for LLM apps, with variable schema checks, golden
snapshots and a diff report in CI.

Prompts in most LLM apps live as f-strings scattered through the code. Someone
tweaks a sentence, nobody sees what every caller now sends to the model, a
variable is renamed and one code path starts sending `None`, and the prompt that
was tested last month is no longer the one in production. promptreg treats
prompts like code that needs review:

- **One file per released version** (`prompts/<name>/v1.j2`, `v2.j2`, ...).
  Callers can pin a version; `latest` is the highest number.
- **A schema for every template**: types, required or default, `enum`,
  `max_length`. Unknown or missing variables are rejected before rendering, and
  a typo inside the template is an error, not an empty string.
- **Sandboxed rendering** (Jinja2 sandbox), so a template cannot reach Python
  internals.
- **Golden snapshots**: example inputs in `cases/` are rendered and stored. In CI,
  `promptreg check` fails when a render changes and prints the unified diff
  and the rough token change, so the PR shows exactly what the model will see.
- **Immutable releases**: a lock file holds the sha256 of every released
  version. Editing `v1` in place fails the check; add `v2` instead.
- **Lint**: variables used but not declared, declared but unused, cases that
  no longer fit the schema, and renders over the template's `max_tokens` budget.

## Install

```bash
pip install -e .
```

Python 3.10+, one dependency (Jinja2).

## A template

`prompts/support_reply/v2.j2`:

```jinja
{#- meta {"description": "Draft a reply to a customer support ticket",
  "max_tokens": 500,
  "variables": {
    "customer_name": {"type": "str", "max_length": 80},
    "ticket_text": {"type": "str", "max_length": 4000},
    "product": {"type": "str"},
    "tone": {"type": "str", "enum": ["formal", "friendly"], "default": "friendly"},
    "refund_limit": {"type": "int", "default": 0}
  }} -#}
You are a support agent for {{ product }}. Use a {{ tone }} tone.
Write a short reply to {{ customer_name }} about the ticket below.
{% if refund_limit > 0 %}
You may offer a refund of up to {{ refund_limit }}. Never promise more.
{% else %}
Do not promise refunds; say the billing team will review the request.
{% endif %}
...
```

Example inputs go in `prompts/support_reply/cases/*.json`.

## Use it from code

```python
from promptreg import Registry

reg = Registry("prompts_root")          # the folder that holds prompts/
text = reg.render("support_reply", {"customer_name": "Asha", "product": "ParcelPro",
                                    "ticket_text": "Where is my order?"})
pinned = reg.render("support_reply", values, version=1)
```

A bad input raises `RenderError` with every problem listed:

```
support_reply@v1 rejected the input: unknown variable 'refund_limit'; unknown variable 'tone'
```

## Command line

```bash
promptreg --root examples/registry list
promptreg --root examples/registry lint
promptreg --root examples/registry render support_reply --set customer_name=Asha --set product=ParcelPro --set ticket_text="Where is my order?"
promptreg --root examples/registry diff support_reply 1 2     # compare versions on every case
promptreg --root examples/registry check --report report.md   # CI gate
promptreg --root examples/registry snapshot                   # accept new renders, update the lock
```

Exit codes: `0` fine, `1` problems found (lint errors, changed or missing
snapshots, an edited release), `2` bad usage or a malformed registry.

`promptreg diff support_reply 1 2` on the example registry:

```
== late_delivery: changed (~46 -> ~77 tokens)
--- support_reply@v1/late_delivery
+++ support_reply@v2/late_delivery
@@ -1,5 +1,7 @@
-You are a support agent for ParcelPro.
-Write a short, polite reply to Asha about the ticket below.
+You are a support agent for ParcelPro. Use a friendly tone.
+Write a short reply to Asha about the ticket below.
+Do not promise refunds; say the billing team will review the request.
+Do not ask for passwords or card numbers.
...
== refund_request: rejected (v1: unknown variable 'refund_limit'; unknown variable 'tone')
2 of 2 case(s) differ
```

## Workflow in a team

1. Change a prompt by adding `v<N+1>.j2` (never edit a released file).
2. Open a PR. CI runs `promptreg check`, fails, and the report shows the diff
   for every example case.
3. Review the diff, then run `promptreg snapshot` and commit the new snapshots
   and lock. CI goes green.

## Limits

- Snapshots cover the rendered prompt, not the model's answer. Pair them with
  an output eval if you need that.
- The token count is a rough estimate (about four characters per token), good
  for spotting budget problems and big jumps, not for billing.

## Tests

```bash
pip install -e ".[dev]"
pytest -q
```

16 tests cover the schema rules, sandboxing, malformed files, lint, snapshot
drift, the release lock, orphaned cases and the CLI exit codes. CI also runs
the example registry and checks that an edited release is caught.

## License

MIT

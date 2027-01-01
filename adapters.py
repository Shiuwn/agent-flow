"""Translate a role invocation to argv, standard input and output destination."""

import json


def render(prompt):
    instructions, context = prompt
    return instructions + "\n" + json.dumps(context, ensure_ascii=False)


def command(args, model, mode, folder, prompt):
    return args, render(prompt), folder / "result.json"


def json_stdio(args, model, mode, folder, prompt):
    instructions, context = prompt
    request = {
        "version": 1,
        "model": model,
        "mode": mode,
        "instructions": instructions,
        "context": context,
    }
    return args, json.dumps(request, ensure_ascii=False) + "\n", folder / "result.json"


def codex(args, model, mode, folder, prompt):
    out = folder / "result.json"
    schema_file = folder / "schema.json"
    schema_file.write_text(json.dumps(prompt[1]["output_schema"]))
    args += [
        "exec",
        "--ephemeral",
        "--no-subagents",
        "--sandbox",
        mode,
        "--output-schema",
        str(schema_file),
        "--output-last-message",
        str(out),
        "--color",
        "never",
    ]
    if model:
        args += ["--model", model]
    args.append("-")
    return args, render(prompt), folder / "stdout.log"


ADAPTERS = {"command": command, "json-stdio": json_stdio, "codex": codex}

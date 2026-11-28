"""ForgeAI — Zero-Trust Agent Factory.  CLI:  build | chat | eval (regression mode)"""
from __future__ import annotations
import argparse, json, os, sys
from .agent import Agent
from .factory import build_agent, make_runner
from .judge import Judge
from .llm import LLM
from .mock_llm import MockLLM
from .intake import DEFAULT_ANSWER


def _llm(a, judge=False):
    if a.mock:
        return MockLLM()
    m = (a.judge_model if judge else a.model)
    return LLM(m, a.backend, a.base_url, max_calls=None if judge else a.max_calls)


def main(argv=None):
    p = argparse.ArgumentParser("forgeai", description="ForgeAI — Zero-Trust Agent Factory")
    sub = p.add_subparsers(dest="cmd", required=True)
    def common(s):
        s.add_argument("--model", default="qwen2.5:3b-instruct")
        s.add_argument("--judge-model", default=None, help="different model for LLM-judge (reduces self-preference)")
        s.add_argument("--backend", choices=["ollama", "openai"], default="ollama")
        s.add_argument("--base-url", default=None)
        s.add_argument("--max-calls", type=int, default=None, help="LLM call budget for the agent model")
        s.add_argument("--mock", action="store_true", help="deterministic fake model (plumbing smoke test)")
    b = sub.add_parser("build"); common(b)
    b.add_argument("--brief", required=True); b.add_argument("--docs", required=True); b.add_argument("--out", required=True)
    b.add_argument("--auto", action="store_true", help="unattended: answer clarifying questions with a default")
    b.add_argument("--strict", action="store_true", help="abort if any requested topic is ungrounded")
    b.add_argument("--approve-requirements", action="store_true")
    b.add_argument("--iters", type=int, default=3)
    c = sub.add_parser("chat"); common(c); c.add_argument("agent"); c.add_argument("--show-trace", action="store_true")
    e = sub.add_parser("eval"); common(e); e.add_argument("agent"); e.add_argument("evalset")
    e.add_argument("--split", choices=["all", "opt", "holdout"], default="all")
    a = p.parse_args(argv)

    if a.cmd == "build":
        appr = (lambda path: input(f"Edit {path} if needed, then press Enter to continue... ")) if a.approve_requirements else None
        build_agent(a.brief, a.docs, a.out, _llm(a), _llm(a, True) if a.judge_model else None,
                    (lambda q: DEFAULT_ANSWER) if a.auto else None, a.iters, strict=a.strict,
                    approve_fn=appr, mock=a.mock)
    elif a.cmd == "chat":
        ag, hist = Agent.from_file(a.agent, _llm(a)), []
        print(f"{ag.d['name']} ready (tools: {ag.d['tools'] or 'none'}). Ctrl-D to quit.")
        while True:
            try:
                q = input("\nyou> ").strip()
            except EOFError:
                break
            if not q:
                continue
            r = ag.ask(q, hist)
            hist.append((q, r["answer"]))
            print(f"agent> {r['answer']}" + (f"\n  sources: {', '.join(r['sources'])}" if r["sources"] else ""))
            if a.show_trace:
                print("  trace:", r["trace"])
    else:  # regression mode: old eval set vs (re)generated agent
        ag_path = os.path.abspath(a.agent)
        defn = json.load(open(ag_path)); cases = json.load(open(a.evalset))["cases"]
        if a.split != "all":
            cases = [c for c in cases if c.get("split", "opt") == a.split]
        res, jud, can = make_runner(_llm(a), Judge(_llm(a, True) if a.judge_model else None), cases, os.path.dirname(ag_path))(defn)
        agg = Judge.aggregate(jud)
        print(json.dumps(agg, indent=2))
        print("judge canary:", "JUDGE_DRIFT" if can["drift"] else "ok")
        for j in jud:
            if not j["passed"]:
                print("FAIL", j["id"], j["type"], j["question"])


if __name__ == "__main__":
    main()

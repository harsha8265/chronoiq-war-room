"""Assemble docs/week3/project_report.md (Google Docs-ready): report body + actual agent prompts
+ vibe-coding prompts + generated evaluation report."""
from config import PROMPTS_DIR, ROOT

W3 = ROOT / "docs" / "week3"
AGENT_PROMPTS = [("shared_rules", "Shared rules (system prompt prefix for every agent)"),
                 ("ic_commander", "Incident Commander"), ("ic_planner", "Remediation Planner"),
                 ("ic_report", "Incident Report Writer"),
                 ("wr_commander", "War Room Commander"), ("wr_strategist", "War Room Strategist"),
                 ("wr_critic", "War Room Risk Critic"), ("wr_report", "War Room Report Writer"),
                 ("investigator", "Evidence analysis inside search_incident_evidence (reused Week 2 single-call investigator)")]


def demote(text: str) -> str:
    return "\n".join(("#" + line) if line.startswith("#") else line for line in text.splitlines())


def main() -> None:
    parts = [(W3 / "project_report_body.md").read_text(encoding="utf-8").rstrip(),
             "\n\n## Appendix A: Agent prompts (verbatim from agents/prompts/)\n"]
    for name, title in AGENT_PROMPTS:
        parts.append(f"\n### {title} (`{name}.md`)\n\n```text\n{(PROMPTS_DIR / f'{name}.md').read_text(encoding='utf-8').strip()}\n```\n")
    vib = (W3 / "vibe_coding_prompts.md").read_text(encoding="utf-8").split("\n", 1)[1]
    parts.append("\n## Appendix B: Vibe-coding prompts used\n" + demote(vib))
    ev = (W3 / "evaluation_report.md").read_text(encoding="utf-8").split("\n", 1)[1]
    parts.append("\n\n## Appendix C: Evaluation report (generated)\n" + demote(ev))
    (W3 / "project_report.md").write_text("".join(parts), encoding="utf-8")
    print("wrote docs/week3/project_report.md", sum(len(p.split()) for p in parts), "words")


if __name__ == "__main__":
    main()

"""Checks the configuration and says whether the API key is set. Calls nothing."""

from jevfmt.config import load_actions, load_study
from jevfmt.secrets import api_key


def main() -> None:
    study, actions = load_study(), load_actions().actions
    print("config/study.yaml is valid")
    print(f"  primary model      {study.decision.primary_model}")
    print(f"  comparison models  {', '.join(study.decision.comparison_models)}")
    print(f"  draft model        {study.llm.draft_model}")
    print(f"  judge model        {study.llm.judge_model}")
    print(f"  timezone           {study.timezone}")
    print(f"  budget per run     ${study.runner.budget_usd:.2f}")
    apps = {a.app for a in actions}
    held_out = {a.app for a in actions if a.held_out}
    print(
        f"config/actions.yaml is valid: {len(actions)} actions, {len(apps)} apps, "
        f"{len(held_out)} held out"
    )
    for name in ("OPENROUTER_API_KEY",):
        try:
            api_key(name)
            print(f"{name}: set")
        except RuntimeError:
            print(f"{name}: missing")


if __name__ == "__main__":
    main()

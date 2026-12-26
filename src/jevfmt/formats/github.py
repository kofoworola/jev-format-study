from jevfmt.formats.rules import Context, Implied, Rules


def issue(r, ctx: Context) -> Implied:
    if r["state"] == "open":
        return [("the issue is", "open, not fixed yet")]
    done = r.get("state_reason") == "completed"
    return [("the issue is", "closed as completed" if done else "closed without a fix")]


def pull(r, ctx: Context) -> Implied:
    if r["merged"]:
        text = "merged"
    elif r["state"] == "closed":
        text = "closed without being merged"
    elif r.get("draft"):
        text = "open, still a draft, not merged"
    elif r["mergeable_state"] == "dirty":
        text = "open, not merged, has merge conflicts"
    elif r["mergeable_state"] == "clean":
        text = "open, not merged, ready to merge"
    else:
        text = "open, not merged"
    return [("the pull request is", text)]


def runs(r, ctx: Context) -> Implied:
    facts: Implied = [("number of runs listed", len(r["workflow_runs"]))]
    said = {"success": "passed", "failure": "failed", "cancelled": "cancelled"}
    for x in r["workflow_runs"]:
        text = said.get(x["conclusion"], x["conclusion"]) if x["conclusion"] else "still running"
        facts.append((f"run {x['run_number']}", text))
    return facts


def release(r, ctx: Context) -> Implied:
    return [(f"{a['name']}, size", f"{a['size'] / 1_000_000:g} MB") for a in r["assets"]]


RULES = Rules(
    noise=frozenset(
        "id node_id url gravatar_id type site_admin user_view_type sha ref tree_id repo repository "
        "head_repository head_sha head base _links reactions performed_via_github_app "
        "author_association active_lock_reason locked check_suite_id check_suite_node_id "
        "workflow_id path pull_requests referenced_workflows run_attempt triggering_actor "
        "merge_commit_sha maintainer_can_modify auto_merge digest content_type uploader "
        "target_commitish immutable labels requested_teams timeline_url avatar_url html_url "
        "followers_url following_url gists_url starred_url subscriptions_url organizations_url "
        "repos_url events_url received_events_url repository_url labels_url comments_url "
        "closed_by_url creator diff_url patch_url issue_url commits_url review_comments_url "
        "review_comment_url statuses_url jobs_url logs_url check_suite_url artifacts_url "
        "cancel_url rerun_url previous_attempt_url workflow_url assets_url upload_url "
        "tarball_url zipball_url browser_download_url documentation_url pull_request_url "
        "issue_dependencies_summary sub_issues_summary parent_issue_url".split()
    ),
    is_error=lambda r: "documentation_url" in r,
    implied={
        "GITHUB_GET_ISSUE": issue,
        "GITHUB_GET_PULL_REQUEST": pull,
        "GITHUB_LIST_WORKFLOW_RUNS": runs,
        "GITHUB_GET_LATEST_RELEASE": release,
    },
)

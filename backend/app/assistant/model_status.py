"""Human-readable failures without pretending retrieval is a model answer."""

MESSAGES = {
    "hosted_output_truncated": (
        "The AI response was cut short, so it was not used. Your job source remains available."
    ),
    "provider_disabled": (
        "AI chat needs setup. You can still ask for updates, find application"
        " links and use your saved documents."
    ),
    "private_content_stays_local": (
        "Your CV, emails and personal question stayed on your laptop. With "
        "this privacy setting, hosted AI can explain a selected public job; "
        "private records and CV tools remain available without a cloud model."
    ),
    "free_hosted_setup_required": (
        "Finish free-plan and Zero Data Retention setup before using hosted AI."
    ),
    "hosted_key_invalid": (
        "The hosted AI key was rejected. Update the key in private credential storage."
    ),
    "hosted_free_quota_reached": (
        "The free API limit has been reached. No paid fallback was used. "
        "Updates and application links still work."
    ),
    "hosted_daily_limit": (
        "Your daily AI request limit is reached. Database updates and application links still work."
    ),
    "hosted_timeout": (
        "Hosted AI did not finish in time. No automatic retry or paid fallback was made."
    ),
    "remote_inference_not_authorized": (
        "Remote AI processing is not authorized. Your documents stayed local."
    ),
    "local_model_memory_unavailable": (
        "Qwen could not load because the laptop has insufficient available memory. Close "
        "unused apps or tabs, then try again. Your question and sources are preserved "
        "locally."
    ),
    "local_model_not_running": (
        "The local AI runtime is not running. Reopen CareerPilot using its private "
        "launcher, then try again."
    ),
    "local_model_timeout": (
        "The local AI did not finish in time. No model answer was accepted. Your sources "
        "are still available."
    ),
    "local_model_digest_changed_or_missing": (
        "The installed model failed its identity check. Private text was not sent to it."
    ),
    "local_model_truncated": (
        "The local AI returned an incomplete answer, so it was not accepted. Try a shorter, "
        "more specific question."
    ),
    "model_rate_limit": ("The AI request limit was reached. Wait a minute, then try again."),
    "local_retry_cooldown": (
        "Wait 30 seconds after the previous local AI attempt before trying again. Nothing "
        "is being retried in the background."
    ),
    "input_limit": (
        "The selected source material is too large for this request. Choose one job or ask "
        "a narrower question."
    ),
    "prior_inference_unresolved_no_retry": (
        "An earlier attempt at this exact question failed or is still unresolved. No "
        "automatic retry was made. Saved sources remain available."
    ),
    "model_budget_exhausted": (
        "The configured inference budget is exhausted. Saved sources remain available."
    ),
}


def failure_message(reason):
    return MESSAGES.get(
        reason,
        "The AI answer failed validation or could not be completed. It was not used. "
        "Your saved sources remain available; this is not a generated answer.",
    )

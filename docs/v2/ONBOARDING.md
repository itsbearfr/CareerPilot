# My profile

## Start a private demo

Use a clean checkout with the locked Python 3.11 environment and assistant extras.
Provision the dedicated empty Phase 0 disposable PostgreSQL endpoint as described in
[Regression baseline](REGRESSION_BASELINE.md). Set TEST_DATABASE_URL for that database
only and keep operator configuration out of the checkout. The launcher uses the same
owner, port, purpose and no-.env checks. Use a dedicated database instance for this
demo. Regression runners reset disposable state and must not share a retained demo.

```powershell
& .venv\Scripts\python.exe scripts/profiles_demo.py --initialize-disposable
& .venv\Scripts\python.exe scripts/profiles_demo.py --serve
```

Open the private launcher at private/profile-demo/OPEN.html on the same machine.
Choose **My profile** on the dashboard. Keep the launch file private. The one-process
login expires and restarting rotates the token. Use Ctrl+C to stop this local listener.
Start again with just --serve to see saved data. The helper supplies three fictional
internships and a local chat workspace. No OAuth account, model or scheduled task
is required. The [existing MVP launcher](MIGRATION_GUIDE.md) also supports --profiles.

## Make a profile

- **Start blank** opens personal information. Enter only what you want saved.
  Add education, graduation year, work permissions, skills, projects, experience,
  certifications and links. Use Save and add another for additional records.
- **Upload résumé** accepts a readable PDF or DOCX. The existing child process parses it
  locally. The normal 8 MiB limit applies unless explicitly configured. English headings,
  labelled names, simple skill lists, project lines, dates and HTTPS links yield up to
  100 suggestions per upload. Scanned pages need manual entry. A link or line is evidence
  of source wording only. Check each proposal for section and line-break mistakes.
- **Explore demo** saves labelled fictional proposals. Keep this separate from real
  profiles. If legacy data is detected, review the import option before creating a profile.

Save and continue advances the stored step. Back and the step menu revisit sections.
Save and exit keeps completed edits and returns to the workspace. Unsubmitted typing
is transient. On phones use the step picker. Completeness lists useful missing details.
To finish with an incomplete profile, resolve all proposals and choose Finish setup.

Add independent availability windows using the suggested names or lowercase custom
identifiers with letters, digits, underscores and hyphens. Confirm each window separately.
For example, winter and part_time can have different dates, weekly limits and locations.

## Review and search

In Review facts, edit a proposed value and confirm it, or reject it. A correction
preserves the original evidence. Use Propose a change under an existing active entry
when replacing it. The verified facts view stays separate from self-confirmed information.
Version history compares and restores earlier profile revisions. Preference history is
independent. A new résumé adds a version to the local library. It cannot replace the
approved base or attachments. Identical bytes reuse the same identity.

Use Preferences to update locations, pay, technology and company choices. Save and see
matches immediately applies these inputs in My matches. The review tab separates
uncertain pay or geographic restrictions when configured. No ranking model changed.
Review preparation shows verified skill gaps and blockers without writing a package.
Existing workspace discovery retains its original filters. Local chat uses personal
filters for opportunity requests without selected context. Integration status refers
to this local host only. No connection, grant, consent or application is created.

If another tab changed the profile, reload before editing again. The system rejects
a stale write. Keep the database and private document library together when disabling
the feature. See [profile architecture](PROFILE_ARCHITECTURE.md) for ownership and limits.

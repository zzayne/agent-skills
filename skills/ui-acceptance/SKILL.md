---
name: ui-acceptance
description: Define and verify user-visible acceptance criteria for frontend bug fixes, interaction changes, and functional UI reviews. Use when a UI looks correct but a user cannot complete a task, or when a change needs browser or device evidence.
---

# UI Acceptance

## Define what the user should experience

Before editing or testing, write down the user's starting point, the action they take, and the result they should see. Turn the reported symptom into an observable pass condition. Include loading, retry, reload, or back navigation when one of those transitions is part of the report. For a review, report findings. For a requested fix, keep the design and surrounding behavior intact unless the change calls for otherwise.

For example, if a recording shows zero duration until playback starts, open a fresh page with a recording of known length. The pass condition is that the player displays the correct total duration **before the user presses Play**. A successful playback check covers a different moment in the interaction.

## Reproduce and exercise the interaction

1. Start at the same entry point and in the same relevant state as the user. Use a local fixture where practical. Record what you observe before the first gesture. For timing-sensitive behavior such as media metadata loading, keep the page in the foreground.
2. Click, tap, or navigate by keyboard as the user would. Follow the interaction through to its visible result. For example, if a dialog blocks a Save button after it closes, click Save normally and check that the edited value appears in the list. A forced click or a direct event-handler call can bypass the obstruction.
3. Gather evidence for the specific claim. For clipping, overlap, or native controls, inspect the rendered screen or screenshot at the affected size. For navigation, check the destination. For persistence, reopen the item or reload the page. DOM properties, network responses, and logs can explain an observation. Distinguish fixture results, live service checks, viewport emulation, and physical device checks in the report.

## Verify the fix and report the result

Run the project's documented build, typecheck, or focused UI checks as applicable. Then repeat the original user journey from its starting state, including any step needed to see that the change took effect. Check both narrow and wide layouts when the behavior depends on viewport size.

For a recurring defect, add or strengthen a regression that asserts what the user experiences. Where practical, run it against the original behavior in an isolated fixture or checkout and confirm it fails for the reported symptom. Use the same check on the fix.

Report which acceptance criteria passed, failed, or remain unverified. For each, state what you actually observed and where, and link relevant evidence if available. If the issue is specific to a browser or device you could not exercise, name that gap. Keep live checks, writes, and deployment within the user's scope and the project's rules.

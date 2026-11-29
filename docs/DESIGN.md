# AgentFlow visual direction

A light engineering workspace with a warm-white graph paper surface and a muted green workflow index. A thin branch line connects the flow names under their parent and marks the selected item. Published items show their version at the end of the row. Runs, approvals and integrations sit in a quieter group. Compact layouts use a labeled strip above the workspace. The graph takes precedence, with the inspector beside it on desktop and underneath at compact widths.

The rail uses mist green `#edf0e9`, ink green `#303d35`, a pressed surface `#e0e7dd` and evergreen `#385a46` for the branch marker. Crimson `#9e324a` stays with the run action and failure states. Indigo, amber, plum, teal and gray distinguish node families in the labeled icons. Nodes have a uniform neutral border and the selected node gets a full semantic outline.

IBM Plex Sans is self-hosted for interface text and headings. IBM Plex Mono distinguishes IDs, model tags, timestamps and JSON. Native controls and a single outline icon family keep focus behavior familiar. Frequent navigation switches immediately. The two rail icon buttons give subtle pointer-press feedback and respect reduced motion. A form supports creating edges by keyboard.

## Navigation review

| Before | After | Why |
| --- | --- | --- |
| Dark stack of equally weighted navigation buttons | Workflow index with a branch guide and a separate operations group | Organizes the rail around the objects being edited |
| Recent workflow names clipped to one line | Two lines with the latest published version at the end | Improves scanning when workflow names share a prefix |
| Icon-only compact navigation | Labeled top strip with a stable active underline | Makes destinations recognizable at touch widths |
| Avatar, privacy caption and local status row | Operator name and a single sign-out control | Leaves room for the user's workflows |

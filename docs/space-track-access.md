# Space-Track access

The [Space-Track documentation](https://www.space-track.org/documentation) and [registration and User Agreement](https://www.space-track.org/auth/createAccount) explain account approval and restrictions on sharing data. A single credential-free catalogue request limited to one ISS record returned HTTP 401 and explicitly required login. No sign-in, catalogue rows, or downloads were tested.

`get_source_access(source="space_track", operation="search")` (also with `operation="download"`) reports `sign_in_required`, links to the official portal, and does not solicit credentials. Universe MCP does not log in to Space-Track or redistribute its data. Account approval is not permission to redistribute records. No other access tiers are exposed.

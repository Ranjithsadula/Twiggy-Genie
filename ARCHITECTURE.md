# How a turn works

```mermaid
flowchart TD
  Browser -->|Bearer and text| Chat
  Chat -->|Optional search planning| Gemini
  Chat -->|SDK client| MCP
  ExternalAssistant -->|Streamable HTTP| MCP
  MCP --> Commerce
  Browser -->|REST| Commerce
  Commerce --> Database[MongoDB]
  Database -->|Order snapshots| Events
  Events -->|SSE| Browser
```

## Boundaries

- main.py authenticates requests and binds the account ID to a ContextVar. A client cannot pass a different user ID to a tool. Passwords use per-user salt and scrypt. Only token digests are stored. Token creation for judges is intentionally separate from registration.
- agent.py opens an authenticated loopback SDK session per turn. The planner can propose a search. The application controls writes, handles selection and quantity changes, and issues one clarifying question when the target is ambiguous. Local parsing covers a limited set of patterns. Gemini only receives search text and never sees raw restaurant descriptions. The chat endpoint emits tool names as they execute, then streams a generated response in words. It does not stream model reasoning.
- commerce.py registers eight typed functions. REST routes call the same functions. The catalogue is loaded into memory after seeding and only approved fields leave the server. Open status follows the dataset is_open flag. Rating filters use restaurant rating. Results rank dishes by rating, ETA and price.
- Travel minutes are the ceiling of Haversine distance in km multiplied by 60/25. ETA adds prep minutes. Multi-restaurant carts assume parallel delivery with the slowest item determining ETA. Address text is a label. Coordinates come from the user or fall back to the city centre. Fees and taxes are omitted.
- store_db.py selects MongoDB by default. mongo_store.py seeds missing records using the original IDs, then reads a catalogue cache. A user document contains the profile, limits, quantities, pending checkout, order snapshots and dialogue context. Each update matches both account ID and the previous revision, then increments the revision. A conflict fails without a partial checkout. The optional SQL adapter retains SQLite and PostgreSQL support. For longer deployments archive old orders before reaching MongoDB’s document size limit.

## Checkout

1. Validate each dish, availability, diet, allergens and full cart total. The account limit applies even if a model proposes a higher budget.
2. Create a random ID and save its expiry and exact cart snapshot in that account. Replacing the cart or profile clears pending approval. A fresh preview replaces the previous one.
3. Chat records which preview it showed. Only a separate affirmative turn uses that ID. On rejection, clear pending approval. Every placement rechecks identity scope, ID, five-minute expiry and snapshot with a revision check.
4. Above ₹2,000 replace the first ID with a second single-use ID and ask again. Final placement stores an order and clears the cart and confirmation in the same transaction. A replay cannot create another order.
5. Derive status from elapsed time on every read. Each stage lasts 30 seconds until delivery at 120 seconds. Cancellation is allowed only before preparation. SSE refreshes the browser on a two-second check when state changes.

## Design trade-offs

| Decision | Benefit | Cost |
| --- | --- | --- |
| Store checkout and orders in one user document | One revision-checked MongoDB write consumes a preview and records an order. | Conflicting edits require a refresh. Growing order histories need archival. |
| Cache the supplied catalogue on startup | Fast lookups with predictable IDs. | Reload the service after catalogue updates. |
| Send chat actions through a loopback MCP client | External and web clients exercise the same tool checks. | Extra HTTP calls add latency. |
| Use a rule-based fallback | Common requests still work during model outages. | Unusual wording and substitutions may fail. |
| Derive delivery stages from time | Restarts preserve simulated progress. | The fixed timeline does not represent real courier movement. |

## Design limits

Direct MCP clients must communicate additional natural-language constraints in tool arguments. Unspecified user preferences cannot be inferred server-side. Declare persistent allergies and diet in the profile. A model cannot see a restaurant description through these tools. The UI uses text nodes for dynamic content. Checkout IDs are bearer capabilities tied to account state. A remote assistant must independently present the preview and get consent. Use a single server process for conversational turn serialization.

## Storage and identity

| Collection | Key | Stored values |
|---|---|---|
| users | random _id | unique sparse email, salted hash, state and revision |
| sessions | token digest | user ID, expiry with TTL index |
| restaurants | source ID | original record |
| dishes | source ID | indexed restaurant_id and dish details |
| migrations | version | first seed marker |

Signup and login issue a signed HS256 JWT containing account ID, random token ID and expiry. Middleware verifies it and matches the exact token digest to an unexpired session. Logout deletes that row. Chat passes the original bearer to a loopback SDK client. External clients connect over HTTPS to the same /mcp route. The model proposes only a search. At most ten tools can run per turn. Cart limits accumulate by minimum price ceiling, minimum ETA ceiling and union of exclusions until the cart is emptied. Profile changes reset pending approvals. A five-minute ID is scoped to one account and the exact preview. Only a write matching the current account revision can succeed.

The frontend lives under frontend and Python modules stay at repository root to simplify local imports, startup and the shared evaluation client. The initial migration runs on startup. For additional schema changes add a versioned migration with explicit upgrade logic before changing the live schema.


## UI synchronization

The UI queues each cart edit and the database applies increments and decrements with a revision check. The 2× and 3× controls set an exact quantity. The same dish can be edited from the menu, the bag or chat. Each account write increments a revision. The browser compares revisions and sample times to ignore stale HTTP responses. It reconnects to the event stream and also polls every five seconds. Progress is derived from server timestamps. Countdown timers never place or advance an order. Saving a profile rechecks cart lines in insertion order, retains compatible lines, and invalidates checkout. The nonveg preference opens a meat-only filter in Explore. Show all restores the mixed menu.

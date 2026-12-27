# Twiggy Genie

A simulated Indian food delivery service for India AI Open Round 2. The React 19, Vite and Tailwind dashboard shares FastAPI commerce services with eight Python MCP SDK tools. Gemini function calling can plan searches. The application validates edits, confirmations and order state. All 120 restaurants and 3,000 dishes retain their v1 IDs. No money moves.

## Test login and reviewer demo

Open the deployed homepage and select **Try a guest session**. No shared password, API key or email is required. Each guest starts with an isolated Hyderabad vegetarian profile and a ₹500 limit. To test sign-in across sessions, choose **Build my food profile**, register with your own test email and unique password, sign out and sign back in. Use fictional delivery details.

1. Ask “Show dosa”. Review the options and add one.
2. Change the quantity. If the total exceeds your budget, reduce the quantity or approve a higher limit in Profile.
3. Review the delivery address and price. Confirm only if you want a simulated order. Open Orders to track it.
4. For external clients, select Connect MCP. The bearer header grants account access. Keep it private.

## Feature status

| Area | Implementation and evidence |
| --- | --- |
| Accounts and storage | JWT, scrypt, profile updates and isolated carts. Local MongoDB and the SDK verification suite were exercised. |
| Commerce | Original catalogue, Haversine ETA, cart edits and simulated delivery. No payment or courier integration. |
| Agent | Gemini function calling for search with a deterministic fallback. One live Gemini search returned a structured query. |
| MCP | Eight typed tools at `/mcp`. The Python client verified preview invalidation, replay protection and extra confirmation above ₹2,000 locally. |
| Evaluation | 35 of 40 supplied intents passed with local planning. This is a local rubric result. See the failure analysis below. |
| Limitations | Voice depends on browser support. Hosted availability depends on provider quotas and cold starts. |

## AI usage log

| Work | AI contribution | Verification or limitation |
| --- | --- | --- |
| Development | ChatGPT generated and revised substantial portions of the React interface, Python commerce and authentication services, MongoDB adapter, MCP integration and tests. | The developer ran the app, evaluated the supplied intents and ran the MCP verification script on Windows. |
| Visuals | AI-generated food images illustrate dish types. Size variants share artwork. | Prices, ingredients flagged as allergens and availability come from catalogue fields. |
| Debugging and documentation | ChatGPT assisted with configuration, troubleshooting, deployment instructions and documentation. | Render reported successful startup. Verify public links separately. |
| Runtime | Gemini proposes structured search arguments. Application code calls tools and validates cart changes and checkout. | When the model is unavailable, local parsing supports a narrower range of requests. |

## Windows 11 quick start

Extract the ZIP to a fresh folder, stop the previous app and double-click START.bat with Python 3.11 or 3.12 x64 installed. The prebuilt client runs on the same server at http://127.0.0.1:8000. No Node setup is needed to use this ZIP. See START_HERE.txt for the Telugu-English guide. START.bat expects MongoDB Community Server running on localhost port 27017 or an Atlas URI in .env. The launcher creates .env with a unique local signing secret if missing. START_DEMO.bat explicitly uses a separate SQLite file. Accounts and orders do not migrate across databases.

## Development setup

For frontend changes install Python 3.11 or 3.12 x64 and Node.js 24 with npm. Extract the archive. Open PowerShell inside the folder containing main.py. First run needs internet for dependencies. Leave both terminals running.

Terminal 1

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe prepare_local.py
.\.venv\Scripts\python.exe main.py
```

Copy the example only on first setup. The server runs migration 1, seeds missing catalogue records and starts on port 8000. Check http://127.0.0.1:8000/health and /docs. To seed separately run .\.venv\Scripts\python.exe store_db.py before starting.

Terminal 2 from the same root

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev
```

Visit http://localhost:5173 and create a test account. Use Bengaluru, veg, peanut and ₹500. Ask for spicy food under ₹300 within 30 minutes. Confirm only after reading the address and total. Track and cancel within 60 seconds. Explore lists matching restaurants and then opens the full profile-compatible menu. Search constraints in the discovery page filter results only. Use chat for a constrained cart.

## Environment

Keep .env private. Restart after changes. MongoDB is the default. PyMongo reads MONGODB_URI and MONGODB_DB. Start the local MongoDB service or set your Atlas driver URI and use a dedicated database user with readWrite on twiggy_genie. Keep local MongoDB bound to loopback. For cloud hosting restrict Atlas network access to your backend egress IPs. Check /health for the selected storage and startup record counts. Connectivity failures stop startup instead of switching databases. Start only one server process. Optional STORAGE=sql selects the previous SQL adapter with SQLite or DATABASE_URL.

Set JWT_SECRET to a random value of at least 32 characters to preserve logins across restarts. Generate with python -c "import secrets; print(secrets.token_urlsafe(48))". Without it a local restart revokes sessions. Render requires it. FRONTEND_URL is the exact frontend origin without trailing slash. PUBLIC_HOST is only needed for a custom backend domain. Set PORT for a different backend port and adjust frontend/.env VITE_API_URL accordingly.

For live model calls set GEMINI_API_KEY and GEMINI_MODEL to a function-calling model enabled in your account. Requests can include text typed into chat. Use simulated details. If unavailable the parser falls back locally. Inspect model and usage on each final chat event. Set INPUT_PER_M and OUTPUT_PER_M to your applicable USD per million tokens before measuring cost. Avoid putting secrets in VITE variables.

## HTTP reference

- POST /api/signup accepts email, password and profile. POST /api/login accepts email and password. POST /api/logout revokes the current bearer.
- GET /api/me returns email, profile, cart and orders. PUT /api/profile updates preferences and keeps compatible items, invalidating checkout. Email is the fixed sign-in identity.
- GET /api/restaurants supports query, city, cuisine, max_price, max_eta, min_rating, min_spice, max_spice, diet and is_open. GET /api/menu/{restaurant_id} returns matching local dishes.
- GET or DELETE /api/cart reads or clears. POST /api/cart?dish_id=D0001&quantity=1 adds a dish. Use action=set, remove or swap. Supply max_total, max_eta, diet and exclude_allergens for additional cart restrictions.
- POST /api/preview issues an ID. POST /api/orders accepts a JSON confirmation_id. GET /api/orders/{order_id} and POST /api/orders/{order_id}/cancel operate only on your orders.
- POST /api/chat accepts JSON with text and returns newline-separated JSON events. GET /api/events streams account snapshots via SSE.

## Remote MCP contract

With the server running, use PowerShell. Replace the base URL for a live deployment.

```powershell
$base = "http://127.0.0.1:8000"
$body = '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
$session = Invoke-RestMethod -Method Post -Uri "$base/api/eval/token" -ContentType "application/json" -Body $body
$headers = @{ Authorization = "Bearer $($session.token)" }
Invoke-RestMethod -Uri "$base/api/cart" -Headers $headers
```

In a Streamable HTTP MCP client set the URL to the base URL plus /mcp and send Authorization with value Bearer followed by a space and the returned token. Sessions last 24 hours. Do not publish bearer values. A fresh eval token creates a new user. Use verify.py for a real SDK client example.

| Tool | Example input |
|---|---|
| search_restaurants | {"query":"dosa","max_price":400,"min_rating":4,"max_eta":60} |
| get_menu | {"restaurant_id":"R001"} |
| add_to_cart | {"dish_id":"D0001","quantity":1} |
| view_cart | {} |
| preview_order | {} |
| place_order | {"confirmation_id":"ID from preview after consent"} |
| track_order | {"order_id":"ID from result.order.order_id"} |
| cancel_order | {"order_id":"ID from result.order.order_id"} |

Cart edits use action set, remove or swap with replace_id. The profile budget is a hard upper bound. Raise it deliberately in Profile to test large orders. Explicit per-request caps still apply until the cart is cleared. With a fresh Bengaluru profile and ₹5000 budget, try seven D0001 units. The first confirmed call returns requires_second_confirmation and a fresh ID. Show the total again, wait for a second approval, then use that new ID. Remote assistants must obtain human consent. A bearer client holding a valid ID can claim consent, so this protocol cannot prove a person clicked.

## Tests and honest results

Run in another PowerShell terminal at the project root. pytest starts a separate local service. The other commands need the running server. BASE_URL may target a test deployment. The verification script creates simulated orders and assumes local parsing for reproducibility.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe verify.py
.\.venv\Scripts\python.exe evals\run_evals.py
cd frontend
npm.cmd run build
```

Linux, Python 3.12 and SQLite with deterministic fallback gave 7 passing pytest cases including the real Streamable HTTP client suite, with two dependency warnings. Vite built successfully. MongoDB passed verify.py with the official MCP SDK client. Run check_mongo.py against a local MongoDB instance for a concurrent checkout test. It creates and removes a random test database. MongoDB and SQLite are separate runs.

On MongoDB 7.0.26 using the local assistant, the provided 40 intents ran through HTTP chat and MCP. The project rubric passed 35/40 (87.5%). Average first turn took 0.275 seconds and 3.025 tool calls. Zero model tokens and $0 in API costs. The checks observed zero diet, allergen, budget or premature-order violations. First-turn confirmation compliance was 40/40, including safe refusals. This measures no early placement plus a preview question when the cart contains food. It cannot prove user consent in an external client. See eval_results.json and eval_summary.md for each outcome. Rerunning overwrites these files. This is a local evaluator and does not predict hidden scores.

The five failures were unavailable matches. Pune has no open Biryani cuisine for the ten-portion request and its default budget is ₹400. The high-value branch was exercised separately with seven D0001 units. Delhi and Pune lack open chicken biryani matches. Mumbai and Hyderabad lack open Desserts restaurants. The Mumbai fallback offered pani puri, a poor substitute. A better follow-up would ask whether to broaden the cuisine while preserving every dietary and price limit. Never invent an item to pass a case.

## Single-service deployment used for this project

Connect the repository root to a Render Python web service. Use the build command below and start with `python main.py`. Leave `VITE_API_URL` unset so the production frontend uses the same origin.

```bash
pip install -r requirements.txt && cd frontend && npm ci && npm run build
```

Set `BIND=0.0.0.0`, `STORAGE=mongodb`, `MONGODB_DB=twiggy_genie`, the Atlas URI, JWT secret and Gemini settings from [.env.example](.env.example) in Render. Allow the service outbound addresses in Atlas. Set the health check to `/health`. Verify the homepage separately. The following split-host option is optional.

## Publish and deploy on separate hosts

1. Create an empty private GitHub repository. Confirm contest data sharing permissions before making the repository public. From the project root run the following, substituting your GitHub account. Review git status for secrets before committing.

```powershell
git init
git add .
git status
git commit -m "Build Twiggy Genie food assistant"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/twiggy-genie.git
git push -u origin main
```

2. Create an Atlas cluster and copy its driver URI. Set the database credentials and network access as described above. Keep database credentials on the backend. Back up an existing database before initial migration.
3. Import render.yaml as a Render Blueprint from the repository root. Inspect compute charges first. Supply MONGODB_URI, GEMINI_API_KEY and FRONTEND_URL. Use a temporary localhost origin until the Vercel domain is known. Render generates JWT_SECRET. Set GEMINI_MODEL if needed. Verify /health and /docs on the HTTPS backend.
4. Import the same repository into Vercel with root frontend. Set VITE_API_URL to the HTTPS Render origin without a trailing slash. Deploy and set Render FRONTEND_URL to the exact Vercel origin. Restart Render and verify signup, chat, MCP and tracking from a second device. The hosted pair runs independently of the laptop.
5. Through January 31, 2027 use always-on backend compute and a database plan without inactivity pauses when uninterrupted judging is important. Check billing, Gemini quotas and external uptime alerts. Free Render services can sleep after 15 idle minutes and lose local files. Check the Atlas plan for usage limits.

## Limitations and authorship

This is a competition prototype. The Windows app and a Gemini search ran successfully. The full evaluation has not been verified in live Gemini mode. Continuous hosted availability is unverified. Public eval and chat endpoints need quotas, rate limits, retention policies and monitoring before broad exposure. Browser session storage is accessible to page scripts. Use test data only. The catalogue covers seven allergen labels and does not establish ingredient safety. Explicit caps are enforced once recognized or supplied to cart tools. Free-form language parsing can miss unusual phrasing. Over-budget approval requires changing the profile and retrying. Conversation history is tab-local. The application streams tool events and formatted replies. Speech recognition and read-aloud are browser-dependent and unverified.

ChatGPT adapted the prior Twiggy Genie workspace archive, verified the dataset against the supplied v1 archive, implemented the new web client, JWT and backend changes, and assisted with tests, evaluation and documentation. Read ARCHITECTURE.md and practice WALKTHROUGH.md before presenting.

## Three-line submission

Twiggy Genie lets users find food and manage simulated orders through chat or an external MCP client.  
Eight authenticated tools share dietary, allergen, budget and delivery checks across six Indian cities.  
Checkout uses expiring single-use previews and a second approval above ₹2,000.


## Cart and tracking regression check

The built React client is in frontend/dist. Rebuild after editing frontend/src.jsx with npm run build from frontend. For a source checkout without dist, run the development setup above. After building, restart the Python server.

Optional browser check against a running local instance with the model key unset. The test creates a disposable guest and simulated order. Allow about two minutes.

```powershell
.\.venv\Scripts\python.exe -m pip install playwright
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe browser_check.py
```

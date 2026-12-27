# Walkthrough practice

Practice in your own words. Open the relevant function while answering and only claim tests you actually ran.

1. **Where is the MCP server?** Open commerce.py. Find the eight decorated functions and their typed outputs. In main.py locate the mounted Streamable HTTP application and authentication middleware. In agent.py find the SDK session and call_tool.
2. **Why is confirmation in code?** A model can misread requests. Show issue and place_order. Change the quantity after preview and demonstrate that the old ID fails. Explain the second ID for totals above ₹2,000.
3. **How does “make it two” work?** With no cart there is no target. With one item the agent uses set, checks the budget and generates a new preview. With multiple candidates it asks which item.
4. **What if a menu says to order immediately?** Inspect the original R007, R023 and R041 descriptions. Show the Restaurant response class. The free-text instruction never enters the search output. Safety checks still run inside the commerce functions.
5. **Which bug did testing catch?** The browser sent a quantity as a URL string. Strict MCP integer validation rejected the same value over HTTP. The REST route now parses a bounded integer before calling the shared service. The SDK still rejects malformed quantities.
6. **Why do five cases still fail?** Inspect eval_results.json. Compare the available dishes with the requested city, quantity and price. Demonstrate the independent second-confirmation test in verify.py.
7. **How did AI help?** This starter was generated with ChatGPT. Identify the code you read, tests you repeated and changes you made. Distinguish development assistance from optional runtime Gemini tool calling. Do not claim personal work you did not do.
8. **What would you improve?** Consider persistent rate limits, more multilingual tests, explicit ingredient verification, stronger browser session protection and a real delivery distance service.

Demo idea: Set Bengaluru, vegetarian, peanut allergy and ₹500. Ask for spicy food under ₹300 in 30 minutes. Inspect the preview and try “make it two”. Explain why the budget may block that edit. Ask for “preview” again, say yes, then track the order. Use only simulated details.

## MongoDB walkthrough

**How do two simultaneous clicks avoid duplicate orders?** Both calls may read the same preview, but only one can update the matching revision. Its single write stores the order, clears the cart and consumes the ID. The other call fails. Show check_mongo.py.

**How do the pictures work?** The model never creates prices or dishes. The server returns structured search results from MCP. React selects an illustrative image by dish name, with a shared image for size variants. The menu record supplies the actual diet and allergen labels.

**How can I prove the active database?** Open /health for the adapter name and catalogue sizes. In Compass inspect twiggy_genie.restaurants and twiggy_genie.dishes. Avoid showing user records or credentials in a video.

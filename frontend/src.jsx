import { Photo, Picks } from "./food";
import React, { useEffect, useState, useRef } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";
const base = (
  import.meta.env.VITE_API_URL ||
  (import.meta.env.DEV ? "http://127.0.0.1:8000" : window.location.origin)
).replace(/\/$/, "");
const initial = {
  name: "",
  address: "",
  city: "Hyderabad",
  diet: "veg",
  budget: 500,
  lat: null,
  lng: null,
  allergens: [],
};
const choices = {
  city: ["Hyderabad", "Bengaluru", "Chennai", "Delhi", "Mumbai", "Pune"],
  diet: ["veg", "nonveg", "jain", "eggetarian"],
};
function Preferences({ p, set }) {
  return (
    <div className="grid grid-cols-2 gap-3">
      {Object.keys(initial).map((k) => (
        <label
          key={k}
          className={["address", "allergens"].includes(k) ? "col-span-2" : ""}
        >
          {{
            lat: "Latitude (optional)",
            lng: "Longitude (optional)",
            budget: "Default limit ₹",
            allergens: "Allergens · comma separated",
          }[k] || k}
          {choices[k] ? (
            <select
              value={p[k]}
              onChange={(e) => set({ ...p, [k]: e.target.value })}
            >
              {choices[k].map((v) => (
                <option key={v}>{v}</option>
              ))}
            </select>
          ) : (
            <input
              value={p[k] ?? ""}
              required={!["lat", "lng", "allergens"].includes(k)}
              placeholder={k === "allergens" ? "peanut, soy, tree nut" : ""}
              onChange={(e) =>
                set({
                  ...p,
                  [k]:
                    e.target.value || (["lat", "lng"].includes(k) ? null : ""),
                })
              }
            />
          )}
        </label>
      ))}
    </div>
  );
}
const steps = [
  "PLACED",
  "ACCEPTED",
  "PREPARING",
  "OUT_FOR_DELIVERY",
  "DELIVERED",
];
function Delivery({ order, offset }) {
  const [, tick] = useState(0);
  const index = steps.indexOf(order.status);
  useEffect(() => {
    if (index < 0 || index >= 4) return;
    const timer = setInterval(() => tick((n) => n + 1), 1000);
    return () => clearInterval(timer);
  }, [index]);
  const left = Math.max(
    0,
    Math.ceil(
      order.placed_at + (index + 1) * 30 - (Date.now() / 1000 + offset),
    ),
  );
  return (
    <div className="delivery" aria-live="polite">
      <small>SIMULATED DELIVERY · {order.order_id.slice(-6)}</small>
      <b>{order.status.replaceAll("_", " ")}</b>
      {index >= 0 && (
        <div className="steps">
          {steps.map((step, i) => (
            <span key={step} className={i <= index ? "done" : ""} />
          ))}
        </div>
      )}
      {index >= 0 && index < 4 && (
        <small aria-live="off">
          {left
            ? steps[index + 1].replaceAll("_", " ") + " in " + left + "s"
            : "Checking latest status…"}
        </small>
      )}
    </div>
  );
}
function App() {
  const [token, auth] = useState(sessionStorage.token || ""),
    [me, sync] = useState(),
    [page, go] = useState("Genie"),
    [p, set] = useState(initial),
    [err, error] = useState(""),
    [busy, wait] = useState(false),
    [log, chat] = useState([]),
    [msg, type] = useState(""),
    [rows, list] = useState([]),
    [menu, show] = useState(""),
    [preview, review] = useState(),
    [voice, voiceOn] = useState(false),
    [answer, say] = useState(""),
    [note, notify] = useState(""),
    [pending, countPending] = useState(0),
    [only, filter] = useState(false),
    queue = useRef(Promise.resolve()),
    latest = useRef(null),
    end = useRef();
  function accept(m) {
    const prev = latest.current;
    if (
      prev &&
      (prev.revision > m.revision ||
        (prev.revision === m.revision && prev.sampled_at >= m.sampled_at))
    )
      return;
    if (
      prev &&
      (JSON.stringify(prev.cart) !== JSON.stringify(m.cart) ||
        JSON.stringify(prev.profile) !== JSON.stringify(m.profile))
    ) {
      review(null);
      chat((l) =>
        l.map((x) =>
          x.kind === "preview" || x.kind === "second"
            ? { ...x, kind: "old" }
            : x,
        ),
      );
    }
    if (!prev || JSON.stringify(prev.profile) !== JSON.stringify(m.profile)) {
      set(m.profile);
      filter(m.profile.diet === "nonveg");
      list([]);
      show("");
    }
    m.offset = m.sampled_at - Date.now() / 1000;
    latest.current = m;
    sync(m);
  }
  async function run(fn) {
    if (busy) return;
    if (pending) {
      error("Finishing your cart update. Please try again in a moment.");
      return;
    }
    wait(true);
    error("");
    try {
      await fn();
    } catch (e) {
      error(e.message);
    } finally {
      wait(false);
    }
  }
  useEffect(() => {
    if (!note) return;
    const timer = setTimeout(() => notify(""), 5500);
    return () => clearTimeout(timer);
  }, [note]);
  function reset() {
    sessionStorage.removeItem("token");
    latest.current = null;
    notify("");
    auth("");
    sync(null);
    set(initial);
    review(null);
    chat([]);
    list([]);
    show("");
    go("Genie");
    type("");
    say("");
  }
  async function api(path, method = "GET", body, stream = false, signal) {
    let r = await fetch(base + "/api/" + path, {
      cache: "no-store",
      method,
      signal,
      headers: {
        Authorization: "Bearer " + token,
        ...(body ? { "Content-Type": "application/json" } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
    });
    if (!r.ok) {
      if (r.status === 401 && token) reset();
      let d = (await r.json()).detail;
      throw Error(
        Array.isArray(d) ? d.map((x) => x.msg).join(", ") : d || r.statusText,
      );
    }
    return stream ? r : r.json();
  }
  const refresh = async () => accept(await api("me"));
  useEffect(() => {
    if (!token) return;
    const ctrl = new AbortController();
    const pull = () =>
      api("me", "GET", null, false, ctrl.signal)
        .then((m) => {
          if (!ctrl.signal.aborted) accept(m);
        })
        .catch((e) => {
          if (!ctrl.signal.aborted) error(e.message);
        });
    chat(JSON.parse(sessionStorage["messages" + token.slice(-12)] || "[]"));
    pull();
    async function connect() {
      while (!ctrl.signal.aborted) {
        try {
          const response = await api("events", "GET", null, true, ctrl.signal);
          const reader = response.body.getReader(),
            decoder = new TextDecoder();
          let buf = "";
          while (!ctrl.signal.aborted) {
            const { done, value } = await reader.read();
            if (done) break;
            buf += decoder.decode(value, { stream: true });
            const lines = buf.split("\n");
            buf = lines.pop();
            for (const l of lines)
              if (!ctrl.signal.aborted && l.startsWith("data: "))
                accept(JSON.parse(l.slice(6)));
          }
        } catch (e) {
          if (ctrl.signal.aborted) return;
        }
        await new Promise((resolve) => setTimeout(resolve, 3000));
      }
    }
    connect();
    const poll = setInterval(pull, 5000);
    window.addEventListener("focus", pull);
    return () => {
      ctrl.abort();
      window.removeEventListener("focus", pull);
      clearInterval(poll);
    };
  }, [token]);
  useEffect(() => {
    if (end.current)
      end.current.parentElement.scrollTop =
        end.current.parentElement.scrollHeight;
    if (token && log.length)
      sessionStorage["messages" + token.slice(-12)] = JSON.stringify(
        log.slice(-50),
      );
  }, [log, answer, page]);
  function profile() {
    return {
      ...p,
      allergens: String(p.allergens)
        .split(",")
        .map((x) => x.trim())
        .filter(Boolean),
    };
  }
  const submit = (fn) => (e) => {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(e.target));
    run(() => fn(data));
  };
  const brand = (
    <strong className="text-xl tracking-tight">
      <b>✦</b> Twiggy Genie
    </strong>
  );
  const warning = (
    <>
      {note && (
        <div className="notice" role="status">
          {note}
        </div>
      )}
      {err && <div role="alert">{err}</div>}
      {busy && <progress />}
    </>
  );
  if (!me)
    return (
      <main className="max-w-5xl mx-auto p-6">
        <div className="flex justify-between">
          {brand}
          <button onClick={() => go(page === "Login" ? "Register" : "Login")}>
            {page === "Login" ? "Create account" : "Sign in"}
          </button>
        </div>
        {warning}
        {token ? (
          <button onClick={reset}>Return to sign in</button>
        ) : page === "Genie" ? (
          <section className="hero">
            <small>FOOD DELIVERY · SIX CITIES</small>
            <h1>
              What are you
              <br /> <b>craving?</b>
            </h1>
            <p>
              Tell Genie your budget, your tastes and what to avoid.
              <br />
              Review every bite before you order.
            </p>
            <button className="hot" onClick={() => go("Register")}>
              Build my food profile →
            </button>
            <button
              onClick={() =>
                run(async () => {
                  const r = await api("eval/token", "POST", {
                    city: "Hyderabad",
                    diet: "veg",
                    budget: 500,
                  });
                  sessionStorage.token = r.token;
                  auth(r.token);
                })
              }
            >
              Try a guest session
            </button>
            <div className="plate">
              <Photo index={47} />
            </div>
          </section>
        ) : (
          <form
            className="box max-w-lg mx-auto my-10"
            onSubmit={submit(async (d) => {
              let r = await api(
                page === "Login" ? "login" : "signup",
                "POST",
                page === "Login" ? d : { ...d, profile: profile() },
              );
              sessionStorage.token = r.token;
              auth(r.token);
              go("Genie");
            })}
          >
            <h2>{page === "Login" ? "Welcome back" : "Create your account"}</h2>
            <label>
              Email
              <input name="email" type="email" required />
            </label>
            <label>
              Password
              <input name="password" type="password" minLength={8} required />
            </label>
            {page === "Register" && <Preferences p={p} set={set} />}
            <button disabled={busy} className="hot">
              {page}
            </button>
          </form>
        )}
      </main>
    );
  const c = me.cart;
  async function discover(params = {}, nonveg = only) {
    const result = await api(
      "restaurants?" + new URLSearchParams({ ...params, limit: 500 }),
    );
    const ids = new Set(
      result.dishes
        .filter((d) => d.veg_type === "nonveg")
        .map((d) => d.restaurant_id),
    );
    list(
      result.restaurants
        .filter((r) => !nonveg || ids.has(r.id))
        .map((r) => ({
          ...r,
          example: result.dishes.find(
            (d) =>
              d.restaurant_id === r.id && (!nonveg || d.veg_type === "nonveg"),
          )?.name,
        })),
    );
    show("");
    go("Explore");
  }
  function discovery() {
    return run(() => discover());
  }
  function edit(id, quantity, action) {
    if (busy) {
      error("Wait for the current action to finish.");
      return;
    }
    error("");
    notify("");
    review(null);
    countPending((n) => n + 1);
    queue.current = queue.current
      .then(async () => {
        await api(
          "cart?" + new URLSearchParams({ dish_id: id, quantity, action }),
          "POST",
        );
        await refresh();
      })
      .catch((e) => error(e.message))
      .finally(() => countPending((n) => n - 1));
  }
  function send(text) {
    if (!text.trim()) return;
    run(async () => {
      go("Genie");
      review(null);
      type("");
      chat((l) => [...l, { user: true, text }]);
      let buf = "",
        result,
        words = "",
        tools = [];
      try {
        const response = await api("chat", "POST", { text }, true);
        for await (let chunk of response.body.pipeThrough(
          new TextDecoderStream(),
        )) {
          buf += chunk;
          let lines = buf.split("\n");
          buf = lines.pop();
          for (let line of lines) {
            let x = JSON.parse(line);
            if (x.tool) tools.push(x.tool);
            if (x.delta) words += x.delta;
            if (x.reply) result = x;
            say(words || tools.join(" → "));
          }
        }
        if (!result) throw Error("Interrupted. Review your cart.");
        await refresh();
        if (voice && window.speechSynthesis)
          window.speechSynthesis.speak(
            new SpeechSynthesisUtterance(result.reply),
          );
        chat((l) => [
          ...l,
          {
            text: result.reply,
            trace: tools.join(" → "),
            kind: result.kind,
            suggestions: result.suggestions,
          },
        ]);
      } finally {
        say("");
      }
    });
  }
  const info = (d) => (
    <small>
      {d.veg_type === "veg" ? "🟢" : "●"} {d.veg_type}{" "}
      {d.jain_friendly ? "· Jain" : ""} · 🌶 {d.spice_level}/5 ·{" "}
      {d.allergens.join(", ") || "No listed allergens"}
    </small>
  );
  return (
    <main className="max-w-[1440px] mx-auto p-4">
      {warning}
      <div className="layout">
        <aside>
          {brand}
          <nav>
            {["Genie", "Explore", "Orders", "Profile", "Connect MCP"].map(
              (x) => (
                <button
                  key={x}
                  className={page === x ? "active" : ""}
                  onClick={() => {
                    if (x === "Profile") set(me.profile);
                    if (x === "Orders")
                      refresh().catch((e) => error(e.message));
                    x === "Explore" ? discovery() : go(x);
                  }}
                >
                  {x}
                </button>
              ),
            )}
          </nav>
          <div className="box">
            <strong>{me.profile.name}</strong>
            <p>
              {me.profile.city} · {me.profile.diet}
            </p>
            <p>Up to ₹{me.profile.budget}</p>
            <small>
              Avoiding {me.profile.allergens.join(", ") || "nothing declared"}
            </small>
          </div>
          <button
            onClick={() =>
              run(async () => {
                await api("logout", "POST");
                reset();
              })
            }
          >
            Sign out
          </button>
        </aside>
        <section className="box min-w-0">
          {page === "Genie" && (
            <>
              <header className="welcome">
                <small>✦ GENIE / {me.profile.city.toUpperCase()}</small>
                <h2>
                  Hi {me.profile.name.split(" ")[0]},<br />
                  what sounds good?
                </h2>
                <Photo index={0} />
              </header>

              {me.orders.length > 0 && (
                <Delivery order={me.orders[0]} offset={me.offset} />
              )}
              <div className="scroll">
                {!log.length && (
                  <>
                    <h3>What’s on your mind?</h3>
                    <div className="flavours">
                      {[
                        ["Biryani", 0],
                        ["Dosa", 5],
                        ["Noodles", 11],
                        ["Desserts", 18],
                      ].map(([name, id]) => (
                        <button key={name} onClick={() => send("Show " + name)}>
                          <Photo index={id} />
                          {name}
                        </button>
                      ))}
                    </div>
                    <p>Or try a quick request</p>
                    {[
                      "Show dosa",
                      "Suggest something spicy under ₹300",
                      "A light Jain lunch",
                      "Track my order",
                    ].map((t) => (
                      <button key={t} onClick={() => send(t)}>
                        {t} ↗
                      </button>
                    ))}
                  </>
                )}
                {log.map((m, i) => (
                  <article
                    key={i}
                    className={
                      m.user ? "mine" : m.kind === "suggest" ? "recommend" : ""
                    }
                  >
                    <small>{m.trace}</small>
                    <Picks
                      message={m}
                      active={i === log.length - 1 && !busy && !pending}
                      send={send}
                    />
                    {i === log.length - 1 &&
                      ["preview", "second"].includes(m.kind) && (
                        <div>
                          <button onClick={() => send("yes")}>
                            Yes, confirm
                          </button>
                          <button onClick={() => send("no")}>No</button>
                        </div>
                      )}
                  </article>
                ))}
                {answer}
                <div ref={end} />
              </div>
              <form
                className="flex gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  e.stopPropagation();
                  send(msg);
                }}
              >
                <input
                  aria-label="Message"
                  placeholder="Try ‘make it two’…"
                  value={msg}
                  onChange={(e) => type(e.target.value)}
                />
                <button disabled={busy} className="hot">
                  Send
                </button>
              </form>
              <button
                onClick={() => {
                  const Speech =
                    window.SpeechRecognition || window.webkitSpeechRecognition;
                  if (!Speech)
                    return error(
                      "Speech recognition unavailable in this browser.",
                    );
                  const rec = new Speech();
                  rec.lang = "en-IN";
                  rec.onresult = (e) => type(e.results[0][0].transcript);
                  rec.onerror = (e) => error(e.error);
                  rec.start();
                }}
              >
                Mic
              </button>
              <button aria-pressed={voice} onClick={() => voiceOn(!voice)}>
                Read aloud · {voice ? "on" : "off"}
              </button>
            </>
          )}
          {page === "Explore" && (
            <>
              <h2>{menu || "Explore nearby"}</h2>
              <p>
                {me.profile.city} · {me.profile.diet} · ₹{me.profile.budget}{" "}
                limit
              </p>
              {me.profile.diet === "nonveg" && (
                <button
                  aria-pressed={only}
                  className={only ? "active" : ""}
                  onClick={() =>
                    run(async () => {
                      await discover({}, !only);
                      filter(!only);
                    })
                  }
                >
                  {only ? "Non-veg only · Show all" : "Show non-veg only"}
                </button>
              )}
              {menu && <button onClick={discovery}>All restaurants</button>}
              <form
                onSubmit={submit(async (d) => {
                  await discover(
                    Object.fromEntries(Object.entries(d).filter((x) => x[1])),
                  );
                })}
                className="grid grid-cols-2 gap-2"
              >
                <input name="query" placeholder="Dish or cuisine" />
                <input name="max_price" type="number" placeholder="Max ₹" />
                <input name="max_eta" type="number" placeholder="Max minutes" />
                <button className="hot">Search</button>
              </form>
              {!rows.length && <p>No matches. Try fewer filters.</p>}
              <div className="gallery">
                {rows.map((d) => (
                  <article key={d.id}>
                    <div className="cover">
                      <Photo name={menu ? d.name : d.example || d.cuisine} />
                    </div>
                    <strong>{d.name}</strong>
                    <p>
                      ★ {d.rating} · {d.cuisine} · {d.eta_minutes} min
                    </p>
                    {menu ? (
                      <>
                        {info(d)}
                        <small>
                          In cart ·{" "}
                          {c.items.find((i) => i.id === d.id)?.quantity || 0}
                        </small>
                        <button onClick={() => edit(d.id, 1, "add")}>
                          + Add ₹{d.price}
                        </button>
                      </>
                    ) : (
                      <button
                        onClick={() =>
                          run(async () => {
                            list(
                              (await api("menu/" + d.id)).dishes.filter(
                                (x) =>
                                  (!only || x.veg_type === "nonveg") &&
                                  x.price <= me.profile.budget,
                              ),
                            );
                            show(d.name);
                          })
                        }
                      >
                        Full menu · from ₹{d.min_price} →
                      </button>
                    )}
                  </article>
                ))}
              </div>
            </>
          )}
          {page === "Profile" && (
            <form
              onSubmit={submit(async () => {
                const saved = await api("profile", "PUT", profile());
                const data = await api("me");
                accept(data);
                set(data.profile);
                review(null);
                const removed = c.items.length - data.cart.items.length;
                notify(
                  "Saved · " +
                    saved.city +
                    " · " +
                    saved.diet +
                    " · ₹" +
                    saved.budget +
                    (removed > 0
                      ? " · Removed " + removed + " incompatible cart line(s)"
                      : ""),
                );
                await discover({}, saved.diet === "nonveg");
              })}
            >
              <h2>Food profile</h2>
              <p>{me.email}</p>
              <Preferences p={p} set={set} />
              <p>
                Saving keeps compatible items, removes items outside your new
                preferences or budget, and resets checkout.
              </p>
              <button disabled={busy || pending > 0} className="hot">
                Approve and save
              </button>
            </form>
          )}
          {page === "Orders" && (
            <>
              <h2>Order history</h2>
              {!me.orders.length && "No orders yet."}
              {me.orders.map((o) => (
                <article key={o.order_id}>
                  <div className="orderpics">
                    {o.items.map((i) => (
                      <Photo key={i.id} name={i.name} />
                    ))}
                  </div>
                  <small>
                    {o.order_id} ·{" "}
                    {new Date(o.placed_at * 1000).toLocaleString()}
                  </small>
                  <b>{o.status}</b>
                  <p>
                    {o.items.map((i) => i.quantity + " × " + i.name).join(", ")}{" "}
                    · ₹{o.total}
                  </p>
                  {["PLACED", "ACCEPTED"].includes(o.status) && (
                    <button
                      onClick={() =>
                        run(async () => {
                          await api("orders/" + o.order_id + "/cancel", "POST");
                          await refresh();
                        })
                      }
                    >
                      Cancel order
                    </button>
                  )}
                </article>
              ))}
            </>
          )}
          {page === "Connect MCP" && (
            <>
              <header className="welcome plum">
                <small>✦ STREAMABLE HTTP</small>
                <h2>Connect your assistant</h2>
                <Photo index={11} />
              </header>
              <p>Select Streamable HTTP and use this endpoint.</p>
              <code>{base}/mcp</code>
              <p>
                Set the Authorization header using the button below. Only paste
                into a trusted client. This grants account access for up to 24
                hours.
              </p>
              <button
                onClick={() =>
                  run(async () => {
                    await navigator.clipboard.writeText("Bearer " + token);
                    error("Header value copied");
                  })
                }
              >
                Copy header value
              </button>
              <p>
                Initialize and list tools. Try view_cart, then
                search_restaurants.
              </p>
            </>
          )}
        </section>
        <aside className="box">
          {me.orders.length > 0 && (
            <Delivery order={me.orders[0]} offset={me.offset} />
          )}
          <h2>Your cart · {c.items.reduce((a, i) => a + i.quantity, 0)}</h2>
          <small>
            {c.address} · {me.profile.diet}
          </small>
          <small>
            Cart limit ₹{c.budget} · ₹{c.budget - c.total} left
          </small>
          <small style={{ display: "block", height: 22 }}>
            {pending > 0 ? "Updating cart…" : "Cart synced"}
          </small>
          {!c.items.length && (
            <div className="empty">
              <div>
                <Photo index={5} />
                <Photo index={22} />
                <Photo index={18} />
              </div>
              <strong>Ready when you are</strong>
              <p>Your chosen dishes will appear here.</p>
              <button onClick={() => discovery()}>Explore restaurants →</button>
            </div>
          )}
          {c.items.map((i) => (
            <article key={i.id}>
              <Photo name={i.name} />
              <strong>{i.name}</strong>
              {info(i)}
              <div className="quantity">
                <button
                  aria-label="Decrease"
                  onClick={() => edit(i.id, 1, "decrement")}
                >
                  −
                </button>
                <strong data-testid="qty">{i.quantity}</strong>
                <button
                  aria-label="Increase"
                  onClick={() => edit(i.id, 1, "add")}
                >
                  +
                </button>
                <b>₹{i.price * i.quantity}</b>
              </div>
              <div className="quantity">
                <button onClick={() => edit(i.id, 2, "set")}>2×</button>
                <button onClick={() => edit(i.id, 3, "set")}>3×</button>
                <button onClick={() => edit(i.id, 1, "remove")}>Remove</button>
              </div>
            </article>
          ))}
          {!!c.items.length && (
            <>
              <h3>
                ₹{c.total} · {c.eta_minutes} min
              </h3>
              {preview ? (
                <>
                  <p>
                    {preview.message ||
                      "Deliver to " +
                        preview.address +
                        "? " +
                        (preview.above_2000 ? "Two approvals required." : "")}
                  </p>
                  <button
                    className="hot"
                    onClick={() =>
                      run(async () => {
                        const r = await api("orders", "POST", {
                          confirmation_id: preview.confirmation_id,
                        });
                        if (r.requires_second_confirmation) review(r);
                        else {
                          review(null);
                          await refresh();
                          go("Orders");
                        }
                      })
                    }
                  >
                    Confirm ₹{c.total}
                  </button>
                  <button onClick={() => review(null)}>Back</button>
                </>
              ) : (
                <button
                  className="hot"
                  disabled={pending > 0 || busy}
                  onClick={() =>
                    run(async () => review(await api("preview", "POST")))
                  }
                >
                  Review order →
                </button>
              )}
              <button
                onClick={() =>
                  run(async () => {
                    await api("cart", "DELETE");
                    review(null);
                    await refresh();
                  })
                }
              >
                Clear cart
              </button>
            </>
          )}
        </aside>
      </div>
    </main>
  );
}
createRoot(document.getElementById("root")).render(<App />);

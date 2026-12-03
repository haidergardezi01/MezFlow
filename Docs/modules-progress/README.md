# MezFlow — Module completion report

**Branch:** `feature/modules-complete` on `haidergardezi01/MezFlow`. Starts at `9d8d3f3`, the code that is live today.
**Prepared by:** Syed Sail Haider Gardezi (2380245)
**Status:**
- All 12 modules from the *Module Page (FYP-I Mid Defense)* are built and tested.
- Everything was checked on localhost.
- Nothing has been merged into `main` (the live site) yet.

> Roman Urdu note: yeh file har module ka kaam, mile hue bugs, tests aur localhost ke screenshots dikhati hai, taake defense mein seedha dikhaya ja sake. Har module ke neeche screenshot laga hai.

---

## At a glance

| # | Module | Owner (doc) | Result |
|---|---|---|---|
| 1 | Identity and Access Control | Khizar | ✅ Email + code sign-up (already live) and **sign-in with an emailed code**. Phone OTP was dropped by decision; email replaces it. |
| 2 | Digital Menu and QR Table Access | Sail | ✅ QR per table, live menu, **manager choice editor** (spice / size / add-ons / remove ingredients) |
| 3 | Table Ordering | Sail | ✅ Shared live cart with who-added-what, one order per table, full server re-check at order time |
| 4 | Kitchen Display System | Talha | ✅ One card per order, **Delayed** filter, station filter, Accept → Cook → Ready → Serve, 60 s undo, cancel with reason |
| 5 | Order Lifecycle & Real-Time Sync | Khizar | ✅ Full state machine (New → Confirmed → Preparing → Ready → Dispatched), live push, reconnect + resync, REST fallback |
| 6 | Prep-Time Tracking & Delay Detection | Talha | ✅ Per-dish prep time, clock from start of cooking, automatic delay flag, category → station mapping |
| 7 | AI-Assisted Dish Explanation | Khizar | ✅ "Explain this dish" in English / Urdu using only the facts the manager chose to share (AI when a key is added) |
| 8 | Billing and Payment | Khizar | ✅ Bill request, server-calculated bill (tax + service charge), cash with change, or card, audit trail |
| 9 | Table Lifecycle | Sail | ✅ Available → Occupied → Awaiting cleanup → Available; payment does not free the table; waiter marks it clean |
| 10 | Management Console | Khizar | ✅ Menu, categories, choices, tables + QR, live sessions, staff roles / access, settings (tax, service charge, hours) |
| 11 | Service Requests & Notifications | Talha | ✅ Call waiter / water / other, waiter queue by waiting time, in-app + browser notifications |
| 12 | Analytics & Operational Records | Khizar | ✅ Real dashboard (no more hard-coded numbers), CSV export, activity log |

**Tests:**
- 63 automated backend tests before this work, **121** now.
- All pass on a fresh database.
- Production build (`next build`) passes for all 13 pages.

**Bugs found and fixed along the way:** 20+, listed per module below. The most serious ones were:
- **QR shortcut:** typing only a table number (`/t/4`) opened table 4 of *any* restaurant.
- **Cart access:** anyone could change or read another table's cart and orders by knowing its id.
- **Order status jumps:** an order could be jumped straight from New to Served through the API.
- **Deleting a table:** deleting a used table also deleted its order history.
- **Live connections:** live screens dropped their connection straight away when Redis was missing, so everything fell back to slow polling.

---

## How to run it locally

```bash
# backend (port 8010, local database mezflow_local)
cd backend
DATABASE_URL=postgresql+asyncpg://<user>@localhost:5432/mezflow_local .venv/bin/alembic upgrade head
DATABASE_URL=postgresql+asyncpg://<user>@localhost:5432/mezflow_local .venv/bin/uvicorn app.main:app --port 8010

# frontend (port 3005)
cd frontend
NEXT_PUBLIC_API_URL=http://127.0.0.1:8010/api/v1 NEXT_PUBLIC_WS_URL=ws://127.0.0.1:8010 npx next dev -p 3005

# tests (fresh database each run)
cd backend
createdb mezflow_test_db
DATABASE_URL=postgresql+asyncpg://<user>@localhost:5432/mezflow_test_db ENVIRONMENT=test DEBUG=false .venv/bin/pytest -q
```

Screens:

| Screen | Address |
|---|---|
| Customer (scan a table QR, or open this link) | `/r/demo-bistro/t/table-4` |
| Kitchen | `/kds` |
| Waiter | `/waiter` |
| Cashier | `/cashier` |
| Manager console | `/admin` |

---

## Module 1 — Identity and Access Control

**What it does now**
- Restaurant sign-up asks for the email, sends a 6-digit code, and creates the workspace only after the right code is entered. This part was already live.
- Login has two options:
  - email + password;
  - **"Email me a sign-in code"**, a 6-digit code that works for 10 minutes and can be used once.
- Login codes and password-reset codes are kept apart. One can never be used as the other.
- Five wrong guesses burn the code, and every failed try says how many attempts are left.
- Asking for a code with an unknown email gives the same answer as a known email, so the page cannot be used to find out who is registered.
- Roles:

  | Role | Opens |
  |---|---|
  | manager | console |
  | kitchen_staff | `/kds` |
  | service_staff | `/waiter` |
  | cashier | `/cashier` |

  Every API checks the role and the restaurant.
- A manager can switch a staff member's access off. They are blocked straight away with: *"Your access has been turned off. Please ask your restaurant manager."*

**Bugs fixed:**
- New staff passwords could be 6 characters (now 8, like everywhere else).
- New staff emails were stored with capital letters.

![Sign in with an emailed code](screenshots/01-login-email-code.jpg)

---

## Module 2 — Digital Menu and QR Table Access

**What it does now**
- Each table has its own unguessable QR token. Scanning it opens the menu in the browser; there is no app to install.
- The menu shows categories, descriptions, images, prices, "sold out" and Urdu names.
- **Choice editor for the manager**, inside the dish window:
  - quick-start buttons for *Spice level*, *Size*, *Add-ons* and *Remove ingredients*;
  - groups can be "pick one" or "pick several", and required or optional;
  - each choice has a +/− price;
  - a choice can be marked sold out or deleted.
- Every change reaches open customer menus without a reload: price, sold-out, new or deleted dishes, categories and choices. A dish pop-up that is already open updates in place.

**Bugs fixed**
- `/r/<restaurant>/t/4` opened **table 4 of any restaurant**. Now the table number only works inside the restaurant in the link, and joining a table needs the real token.
- New choices came back in random order, because every choice had sort order 0.
- Changing a choice's price was not pushed to open menus.

![Customer menu](screenshots/02-customer-menu.jpg)
![Dish details and customer choices editor](screenshots/02-admin-dish-details-and-choices.jpg)

---

## Module 3 — Table Ordering

**What it does now**
- Everyone at the table shares one cart, which updates live. Each line shows who added it.
- One order is sent for the whole table, with a lock so two people cannot send at the same moment.
- When the order is sent, the server checks every line again against today's menu:
  - the dish is still on this menu and available;
  - the choices are still valid and available;
  - required choices are present;
  - **today's prices** are used.

  This means a dish that sold out, or a price that changed after it went into the cart, cannot slip through.
- Tax and service charge are added once, on the final bill. The cart and the order page show the food total, with a note saying so.

**Bugs fixed**
- **Any made-up diner id could change, clear or read another table's cart.** Now only diners who joined that table can, and only while the cart is open (not while sending, and not after payment).
- Order details and the list of a table's orders were public. Now only that table's diners, or that restaurant's staff, can see them.
- The order page showed a "Total" with tax but no service charge, which was a different number from the bill.

![Shared cart](screenshots/03-shared-cart.jpg)

---

## Module 4 — Kitchen Display System

**What it does now**
- One card per active order, showing:
  - order number, table and who ordered;
  - items, choices and notes;
  - a timer with the target time.
- Filters:
  - by status: **All / New / Prep / Ready / Delayed**;
  - by station: **Grill / Fry / Hot Kitchen / Beverage**.
- One tap moves the order on: **Accept → Start preparing → Mark ready → Serve**. Undo works for 60 seconds.
- **Cancel order** needs a reason, which the table sees.
- Works on any tablet or laptop (1 to 5 columns). Shows LIVE, or SYNC when it is polling.

**Bugs fixed**
- The admin form saved stations named `fryer`, `drinks` and `dessert`, while the kitchen filtered on `fry` and `beverage`. Those dishes never showed under their station. Now there is one list, and migration 007 fixes the old rows.
- Undo could bring back an order that had already been served.

![Kitchen: accept order](screenshots/04-kds-accept-order.jpg)
![Kitchen: Delayed filter](screenshots/06-kds-delayed-filter.jpg)

---

## Module 5 — Order Lifecycle and Real-Time Synchronisation

**What it does now**
- The server enforces the state machine: **New → Confirmed → Preparing → Ready → Dispatched**, and **Cancelled** before Ready. Invalid jumps are refused.
- Each step stores its time. The customer tracker shows the time of every step and "about N min" while the food is cooking.
- Live push goes to the customer page, the kitchen, the waiter, the cashier and the console.
- If the live connection drops, each screen reconnects with back-off and reloads its data so nothing is missed. While it is disconnected, it polls every 3–4 seconds.
- The server tells each screen whether Redis is available to pass events between server instances. If it is not, which is the case on Vercel today, the screen keeps a background poll running so updates from another instance still arrive.

**Bugs fixed**
- The status API could set any status with no checks, history, timestamps or kitchen update. Now it goes through the same rules as the kitchen buttons.
- **Without Redis every live connection closed straight away**, so all screens were really polling. Fixed.
- When Redis was up, every event was delivered twice (double chime, double refresh).
- The customer order page never reconnected after the connection dropped.
- Anyone who knew a restaurant id could watch its kitchen feed. Now it needs a staff login. The table feed needs a diner of that table.

![Order tracker with step times](screenshots/05-order-tracker-times.jpg)

---

## Module 6 — Preparation-Time Tracking and Delay Detection

**What it does now**
- Each dish has an expected prep time. An order's target is its slowest dish.
- The clock runs **from the start of cooking**; while the order waits it runs from placement. It stops when the food is ready.
- The card turns amber at 80% of the target and **DELAYED** after it. The same rule runs on the server and on the screen.
- Category → station mapping:
  - every category has a kitchen station, and new dishes inherit it;
  - changing a category's station moves all its dishes.

**Bugs fixed**
- The prep time was saved but never used. Every order was treated as 15 minutes, and anything over 10–15 minutes was flagged.

---

## Module 7 — AI-Assisted Dish Explanation

**What it does now**
- In the dish window the manager fills in ingredients, flavour, texture, spice level and portion. Each one has a **Share** tick.
- The customer taps **Explain this dish** and picks English or **اردو**.
- The answer uses **only the ticked facts**. Unticked facts are never sent to the customer, not even in the menu API.
- With an `AI_API_KEY` (Gemini), the shared facts are turned into a friendly paragraph. The model gets only those facts and is told not to add any.
- With no key, or if the AI fails, the facts are shown as written and labelled *"From the restaurant's own details"*. They are never labelled as AI.

**Bugs fixed:** a fact the manager did *not* share could still be seen in the public menu API.

![Explain this dish](screenshots/07-explain-this-dish.jpg)

---

## Module 8 — Billing and Payment

**What it does now**
- The customer opens **Bill** to see the running bill, then taps **Ask for the bill**. Waiters and the cashier are alerted.
- The server builds the bill from its own order records and the restaurant's **tax %** and **service charge %**. It is calculated again at the moment of payment, and nothing from the phone is used.
- The cashier records **cash** (the screen shows the change to return) or **card**. Payment is refused:
  - while any food is still in the kitchen;
  - if the bill has already been paid.
- After payment the session is closed and the customer sees *"Paid by cash. Thank you…"*.
- Bill requested, bill paid and table status changes go into the activity log.

![Customer bill](screenshots/08-customer-bill.jpg)
![Cashier taking cash with change](screenshots/08-cashier-payment.jpg)

---

## Module 9 — Table Lifecycle

**What it does now**
- The table state is separate from the order state: **Available → Occupied → Awaiting cleanup → Available**.
- Payment closes the dining session but **does not free the table**. It goes to *Needs cleaning*.
- A waiter taps **Mark cleaned**. Nobody can start a new session on a table that is being cleaned.
- Waiters, cashier and manager all see a live table board.

**Bugs fixed:** waiters and cashiers were sent to `/waiter` and `/cashier` after login, but those pages did not exist (404).

![Waiter station](screenshots/09-waiter-station.jpg)
![Paid: table now needs cleaning](screenshots/09-paid-table-needs-cleaning.jpg)

---

## Module 10 — Management Console

**What it does now**
- **Menu:**
  - dishes with prep time and station;
  - categories (rename, change station, delete only when empty);
  - choices;
  - sold-out switch.
- **Tables & QR:** create, rename, change seats, print or download the QR, regenerate a QR. A table can be deleted only if it was never used.
- **Live floor:** every table's state, plus active sessions (seated time, diners, orders, food in the kitchen, running total, bill requested).
- **Staff:**
  - add staff;
  - change a role;
  - switch access off or on;
  - set a password.

  You cannot remove your own manager access, and the restaurant always keeps at least one active manager.
- **Settings:**
  - name, phone and address;
  - tax %;
  - service charge %, with a worked example;
  - opening hours for each day.
- **Phone layout:** a tab bar appears on small screens.

**Bugs fixed**
- Deleting a used table also deleted its orders.
- A deleted category's dishes were hidden but could still be ordered.
- The console had no way to switch tabs on a phone.
- "Current Session" was shown on every manager card.

![Live floor and active sessions](screenshots/10-admin-live-floor.jpg)
![Settings](screenshots/10-admin-settings.jpg)
![Staff roles and access](screenshots/10-admin-staff-roles.jpg)

---

## Module 11 — Service Requests and Notifications

**What it does now**
- The customer taps **Help**, then **Call a waiter**, **Water refill** or **Something else** (with a note). The same request is never duplicated. The customer then sees *"Local Waiter is on the way"*.
- The waiter station has one queue for everything a waiter must do: requests, bills, food ready to serve and tables to clean. It is sorted by waiting time, then by table.
  - Requests have **On my way** and **Done** buttons.
  - New items play a chime and show a browser notification.
- Customers get browser notifications for food ready, request picked up and bill paid. The browser asks for permission on the first tap.

![Help: water refill request](screenshots/11-help-water-request.jpg)

---

## Module 12 — Analytics and Operational Records

**What it does now**
- **Reports** replaces the hard-coded "4.8 min" and "100%" cards. It shows:
  - orders: served, open and cancelled;
  - average prep time, and average time to accept;
  - delayed rate;
  - money collected, and food sold;
  - figures by day, by category, by station, and the top dishes.

  Filters: Today, 7 days, 30 days, a custom date range, and a category. Days are counted in Pakistan time.
- **Download CSV:** one row per order, with time, table, status, dishes and choices, total, who placed it, accept and prep minutes, delayed, and cancel reason. The file is in an Excel-friendly format.
- **Activity log:**
  - every order change, payment, table change, menu edit, staff change and sign-in;
  - shows who did it and when;
  - can be filtered, and opens to the full details;
  - is read-only.

![Reports](screenshots/12-reports.jpg)
![Activity log](screenshots/12-activity-log.jpg)

---

## Independent review (whole branch) — 16 findings, all fixed

A separate reviewer read the full diff `9d8d3f3..HEAD` without seeing my notes. Every finding was checked in the code, fixed, and covered by a test in `backend/tests/test_review_fixes.py`.

| # | Finding | Fix |
|---|---|---|
| 1 | A payment could close the table while an order was being placed, so that order was never billed; two cashiers paying at once gave a 500 | Payment locks the session row and recalculates the bill under the lock; a second payment gets "already paid" (409) |
| 2 | A real table's QR token could be fetched from the public restaurant name + table number, allowing remote ordering | Short table links work only for the public demo restaurant; real restaurants need the printed QR token |
| 3 | With Redis on, the kitchen screen ignored new-order events | Kitchen refreshes on every new order |
| 4 | A table that never ordered (or whose orders were all cancelled) could never be closed and stayed "Occupied" | Waiter/cashier button **Close table (nothing to pay)** → table goes to cleanup |
| 5 | The CSV could carry spreadsheet formulas from a diner's name | Cells starting with = + - @ are made plain text |
| 6 | Cancelled tickets stayed on other kitchen screens | Removed on every screen |
| 7 | A switched-off staff member could still use Google sign-in | Switched-off accounts are refused on every sign-in path |
| 8 | Cashier could collect an old total if the bill changed while the dialog was open | Payment carries the total the cashier saw; if it changed, it is refused and the new bill is shown |
| 9 | An item added while another diner was sending the order could disappear | Only the lines that went into the order are removed from the cart |
| 10 | The sign-in code request revealed which emails have accounts | Same answer for every email |
| 11 | Sending empty values to settings/table edit caused a server error | Empty values are ignored |
| 12 | Any staff role could cancel an order without a reason through the status API | Cancelling only from the kitchen screen, with a reason |
| 13 | Help requests from paid tables stayed in the waiter queue | Closed automatically when the table pays or closes |
| 14 | The CSV table column was often blank | Falls back to "Table N" |
| 15 | Staff screens reloaded everything on every live message | Ignores housekeeping messages and groups bursts into one refresh |
| 16 | Two people scanning at the same moment could open two sessions for one table | Database rule: one open session per table (migration 012); the second scan joins the first |

---

## Database changes (migrations)

| Migration | What it does |
|---|---|
| 007 | Renames old station names; any unknown station becomes `hot_kitchen` |
| 008 | Default kitchen station per category |
| 009 | Payments table, bill-request time, restaurant tax / service charge / opening hours |
| 010 | Service requests table |
| 011 | `purpose` on codes (password reset vs sign-in) |
| 012 | At most one open dining session per table (closes any duplicates first) |

Each one was tested up → down → up on a fresh database. **None of these (007–012) have been run on the live Neon database yet.**

## Commits on the branch

```
4c960fc feat(explain): "Explain this dish" in English or Urdu from shared restaurant facts
3320c62 feat(auth): sign in with an e-mailed code
278a86a fix(menu): station rule only on input; migration 007 maps unknown stations
368fad1 feat(reports): real dashboard, CSV export, activity log
40ade27 feat(lifecycle): accept step, cancel with reason, step times, reliable live updates
bce30e5 fix(ordering): only a table's diners can read or change its cart and orders; one total rule
c2d098f feat(menu): manager choice editor, live menu updates, full cart recheck at order time
51b3ef8 feat(console): settings screen, staff roles and access, category and table editing, live floor
83cdad7 feat(service): diner help requests, waiter queue, browser notifications
e003bfc feat(billing): bill request, cashier payment, table cleanup, waiter and cashier screens
1491774 feat(kds): prep clock from start of cooking, per-dish targets, Delayed filter, category stations
51e4cdf fix(security): scope QR lookup, enforce order state machine, recheck cart at submit
```

## Still to do before going live

1. ~~Independent code review~~ — done, 16 findings fixed (see above).
2. With your OK:
   1. Run migrations 007–011 on Neon.
   2. Merge the branch into `main`.
   3. Smoke-test mezflow.vercel.app.
3. Optional:
   - add `AI_API_KEY` in Vercel for AI-written explanations;
   - add Upstash Redis for instant cross-server live updates (screens already fall back to polling).

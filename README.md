# Sick-day reassignment

A small demo for daily dispatch at a home-cleaning company, from the **dispatcher's** point of
view. When a cleaner reports sick (for one day or longer), the system releases their visits in
that period. For each visit, the dispatcher sees who could take it, ranked with reasons, and
**offers the shift to one or more cleaners at once**. If nobody can take a visit, the system
sends the customer a **reschedule notice automatically**.

Cleaners would answer offers in their own app, which is outside this prototype, so offers stay
*waiting for an answer* here. Nothing is actually sent: offers and notices are stored and shown.
All data is fictional.

The problem, key choices, testing and unfinished parts are described in [choices.md](choices.md).

## Getting started

Requires **Python 3.10 or newer** (`python3 --version`) and **git**.

**1. Download the code from GitHub**

```bash
git clone https://github.com/uyenmh/sick-day-reassignment.git
cd sick-day-reassignment
```

Without git: on the [repository page](https://github.com/uyenmh/sick-day-reassignment), choose
**Code → Download ZIP**, unzip it, and open a terminal in the unzipped folder.

**2. Install the dependencies** in a virtual environment, so nothing is installed system-wide:

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

**3. Start the app**

```bash
python3 app.py                   # Windows: python app.py
```

Open <http://localhost:5000> in a browser. Stop the server with `Ctrl+C`. If port 5000 is
already in use (on macOS, AirPlay Receiver uses it), start the app on another port:
`python3 -c "from app import create_app; create_app().run(port=5001)"`.

**4. Run the tests** (optional)

```bash
pytest
```

The database (`demo.db`, SQLite) is created and filled with the fictional demo week on first
start. Use **Palauta demo alkuperäiseen tilaan** in the UI (or `POST /api/reset`) to start over.
Next time, start again with `source .venv/bin/activate` and `python3 app.py` in the project folder.

## Visit states

| In the UI | Meaning |
|---|---|
| **Vuoro hyväksytty** (blue) | The visit has its cleaner. |
| **Ei tekijää** (red) | Released by a sick report; the dispatcher hasn't offered it yet. |
| **Vuoro tarjottu** (purple) | The dispatcher offered it to one or more cleaners; waiting for someone to accept in their app. |
| **Uudelleenajoitusilmoitus lähetetty** (amber) | Nobody could take it; the customer was sent a reschedule notice. Final. |

## Try it

The demo covers one work week, Mon 7.12.–Fri 11.12.2026. Pick the day from the tabs at the
top; a red number on a tab shows how many visits that day have no cleaner.

1. On Monday, click **Kirjaa sairaaksi** (record as sick) next to *Aino Virtanen*. The dialog
   defaults to **1 day**; set e.g. 7 for a longer illness and it shows the period
   (*Sairaana 7.12.–13.12.2026*). Confirm, and her visits in that period move to the red
   *Ei tekijää* (no cleaner) row on each day.
2. **08:00 Koivisto**: the panel lists who could take it, best match first, with reasons (Mikko
   has visited before and comes from nearby). Tick Mikko and Linnea (or **Valitse kaikki**,
   select all) and click **Tarjoa vuoroa valituille** (offer to selected). The visit turns
   *Vuoro tarjottu*, and the panel lists the offers and when they were sent. Anyone not yet
   offered stays under *Tarjoa myös* (also offer to), so you can offer to more people later.
   **Peru tarjous** (withdraw offer) on an open offer takes it back; if it was the last one, the
   visit returns to *Ei tekijää*, and you can offer it again.
3. **10:30 Laaksonen**: only Sara can take it. Jussi is excluded (dog allergy); the reasons are
   under *Ei käytettävissä*. Offer it to Sara.
4. **14:00 Rantanen** (the exception case): nobody could take it (cat allergies, other visits,
   shifts ending), so the system sent the reschedule notice right away. The panel shows the
   notice and when it was sent.
5. **An offered cleaner falls sick.** Now record Sara as sick too. Her offer for Laaksonen is
   withdrawn, and nobody else can take it, so Laaksonen gets a reschedule notice automatically.
   Record Mikko as sick, and his offer for Koivisto is withdrawn, but Linnea's stays open. (Had
   Koivisto been offered only to Mikko, it would go back to *Ei tekijää* for you to offer again.)

Every step is written to the event log (*Tapahtumaloki*).

## How offers work (`db.py`)

**The dispatcher offers** (`offer`): one or more cleaners at once, only for a visit without a
cleaner. Every cleaner is checked against the rules on the server; if any of them can't take the
visit, nothing is offered and the reasons are returned. A cleaner can't be offered the same
visit twice.

**The dispatcher withdraws** (`withdraw_offer`): a pending offer, e.g. one sent by mistake. The
cleaner can be offered the visit again later. Withdrawing the last offer is not the same as
nobody being able to take the visit, so it doesn't notify the customer.

**The system keeps things consistent** (`reconcile`, after every sick report for each day in the
sick period, and after a withdrawn offer). For each visit without a cleaner, it:

1. withdraws pending offers from cleaners who can no longer take the visit (they fell sick);
2. marks the visit *Vuoro tarjottu* if any offer is still pending, otherwise *Ei tekijää* if
   someone could still take it;
3. sends the customer a reschedule notice if nobody can take it at all.

It never sends offers by itself. A sick report and a sent notice can't be undone.

## How eligibility works (`matching.py`)

**Hard rules.** Any one of these excludes a cleaner, and every rule that fails is listed:
already sick, visit outside their shift, overlaps another visit (including a 30-minute travel
buffer), allergic to the customer's pets, or the visit would exceed their daily hour limit.

**Soft rules.** These order the list of cleaners the dispatcher can offer to, and explain each
one's fit:
- +3 if the cleaner has visited this customer before
- +2 if they come from the same area, +1 if from a nearby one ("coming from" means their previous visit that day, or their home)
- +0.25 for each spare hour left in the day, so work spreads more evenly

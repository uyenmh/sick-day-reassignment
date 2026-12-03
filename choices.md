# Problem, key choices, testing and unfinished parts

## The problem

When a cleaner calls in sick, their visits need a new cleaner quickly, and customers who can't
get one need to hear about it. This demo provides a way to assign and reassign shifts, and an
automated system that informs the customer when no cleaner is available.

## What the demo does

The demo shows the basic functionality of reassigning shifts from a **dispatcher's**
perspective. The dispatcher can:

- mark a cleaner as sick, for one day or several, which releases the cleaner's visits in that period
- offer a released visit to one or more cleaners at once
- withdraw an offer

When nobody is able to take a visit, the system automatically sends the customer a reschedule
notice. Nothing is actually sent: offers and notices are stored and shown in the UI.

## Key choices

- **The dispatcher decides, the system advises.** The app filters out cleaners who can't take a
  visit (sick, outside their shift, another visit too close in time, allergic to the customer's
  pets, or over their daily hours) and ranks the rest by fit. A person makes the final choice,
  because they know things the system doesn't.
- **Offers to several cleaners, not an assignment to one.** Nobody is given a shift they didn't
  agree to, and a replacement is found faster than by asking one cleaner at a time.
- **Every choice is explained.** An excluded cleaner shows every reason they can't take the
  visit, not just the first one, and a ranked cleaner shows why they fit (e.g. has visited the
  customer before, is coming from a nearby area).
- **Automation only where there's nothing to decide.** The customer's reschedule notice, and
  withdrawing offers from cleaners who fall sick themselves, happen automatically. Choosing whom
  to offer a visit to stays with the dispatcher.
- **The rules are checked on the server.** The browser can't offer a visit to a cleaner who
  can't take it; such a request is rejected with the reasons, and nothing is saved.
- **Five days of demo data.** Cleaners can be marked sick for several days, so the demo shows a
  work week (Mon 7.12.–Fri 11.12.2026) instead of a single day. The mock data is the same for
  every day.

## Testing

- **Automated tests (pytest):** they test the functionality individually, and through the API.
  Run them with `pytest`.
- **Manual testing** of the UI in a browser.

## Not implemented

The customer's and the cleaner's sides are out of scope. For example:

- cleaners can't accept or reject offers, or limit their availability, so offers stay *waiting
  for an answer*
- customers can't reschedule their visits

There are also gaps on the dispatcher's side:

- **Offers don't expire.** If nobody accepts an offer, the visit stays *Vuoro tarjottu*, and the
  dispatcher can't send the customer a reschedule notice themselves.
- **Sick periods are locked in.** A sick period always starts on the day being viewed, and can't
  be shortened or cancelled if the cleaner recovers early.
- **Travel times are estimated.** A 30-minute buffer between visits and a table of neighbouring
  areas stand in for real travel times.

# Decisions

- Use OpenRouter Chat Completions with Gemma 4 26B free by default and allow Gemma 4 31B free for rehearsal. The deterministic fallback remains the offline demo path.
- Use a two-second simulated status update for S1 and S2. Start S1's eight-second reversal delay after the credit so the wallet change is visible.
- Report S3 as ambiguous when the sources disagree, even though its amount also exceeds the credit cap.
- Run S4's two follow-up status checks at five and ten simulated seconds. Use Bank X for S4 so two S4 runs followed by S5 demonstrate three distinct failures.
- Keep voice controls hidden until the corresponding language has been verified and enabled in the local configuration.
- Use Gemma 4 31B free as OpenRouter's default fallback and reject paid model IDs in the demo configuration.
- Make the Operations walkthrough preview its checkout and customer before starting, with a short checkout pause and three times the normal gap between simulated checks.
- Update the existing over-limit case when final bank evidence arrives. Send customer updates for material changes and skip unchanged status on automated rechecks.
- Use presenter-controlled merchant events and a separate append-only merchant ledger. Simulate a 24-hour grace period and a ₹600 combined cap for the dual advances on one bill.
- Pause new simulated checkouts only for an overdue bill. The matching payment clears the hold. A dispute pauses collection and sends the outstanding advance to a specialist for review.
- Publish a browser-local deterministic build on GitHub Pages. Reuse the Python policy and SQLite, and isolate each visitor's tab from other runs.

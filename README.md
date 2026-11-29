# Resolve AI

Local UPI payment-support simulation for the Paytm Build for India AI Hackathon.

Setup from the repository root with Python 3.11+ and Node 22+:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd --prefix frontend install
```

Start the backend and frontend in separate terminals:

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app
```

```powershell
npm.cmd --prefix frontend run dev
```

Copy `.env.example` to `.env` in the repository root and set `OPENROUTER_API_KEY` for live model calls. Keep `.env` local. Set `NO_LLM=1` for the deterministic demo or `REPLAY=1` for offline playback with deterministic fallback.

Run tests with `.\.venv\Scripts\python.exe -m pytest`.

## Hosted browser demo

The GitHub Pages version runs the deterministic Python simulator and SQLite inside a browser worker using Pyodide. Each open tab has its own simulation and refreshing starts a fresh session. It uses the same policy, wallet and merchant ledgers, and scenario fixtures as the FastAPI app. Use the local FastAPI version for live OpenRouter calls or ElevenLabs audio.

Build the static version with `npm.cmd --prefix frontend run build:hosted`. Publish the contents of `frontend/dist-hosted` as a static site.

## OpenRouter models

`OPENROUTER_MODEL` defaults to Gemma 4 26B free. OpenRouter can try Gemma 4 31B free on eligible request failures. Set `OPENROUTER_FALLBACK_MODELS` to a comma-separated list to customize this order, or leave it empty for one model. To use OpenRouter's automatic free routing for every call, set `OPENROUTER_MODEL=openrouter/free` and leave `OPENROUTER_FALLBACK_MODELS` empty. The app accepts free model variants and `openrouter/free`.

The free variants share the account's OpenRouter quota. Model fallback can help when a model or provider is unavailable. If the account hits its shared cap or the agent times out, Resolve AI finishes the event with deterministic tools and templates.

## Demo and replay

- Open `http://localhost:5173/#/ops`. Select a scenario to see its checkout story and the matching customer before starting. The standalone customer screen is at `http://localhost:5173/#/customer`.
- Reset, select S1, and click **Start S1**. The **What happened** timeline keeps each milestone visible while the customer pane shows Asha’s payment, wallet activity, and Hindi updates. **Walkthrough** pace leaves more time between checks and shows the temporary credit for roughly 24 seconds before the simulated reversal. **Standard** uses the original demo timing.
- Select S2, S6, and S5 for the guardrails. Open a specialist case from its timeline. For Bank X’s circuit chip and aggregate counts, expand **Simulation counts and bank health**. Expand **Technical trace** to see the tool calls.
- To keep the backend terminal quiet during a presentation, start Uvicorn with `--no-access-log`. The screens continue their local one-second polling.
- After a fresh reset, run S4 twice, waiting for each to credit, then run S5 to demonstrate the Bank X alert. S3 demonstrates conflicting bank and merchant statuses.
- For live recording, set `NO_LLM=0`, `REPLAY=0`, and `RECORD=1`, restart the backend, reset the simulation, and run each scenario. Successful model responses are saved by scenario and transaction in `backend/recordings`. A complete run uses multiple OpenRouter requests and is subject to the account and upstream rate limits.
- For offline replay, set `NO_LLM=0`, `REPLAY=1`, and `RECORD=0`, then restart and reset. Replay runs the tools locally and uses the deterministic pipeline if a response is missing. Use `NO_LLM=1` to run the entire demo deterministically.

## Merchant journeys

Open `http://localhost:5173/#/merchant`. Each bill shows the simulated bank status, a customer wallet and a merchant settlement balance. The presenter advances the journey using the buttons for that bill.

- **M1 Restaurant.** Start the bill and select **Verify and issue temporary credits**. **Original payment arrives** closes both advances. To show the other ending, use **Bank confirms reversal**, then **Advance past due date**. Try starting another bill for Meera to demonstrate the checkout hold. Use **Approve ₹300 payment** on the existing bill to settle the merchant advance and lift the hold.
- **M2 Grocery.** Match a delayed original payment so the cashier can see the bill is paid.
- **M3 Salon.** Record the original and second payment. The merchant keeps one bill payment while the specialist case holds both references.
- **M4 Online shop.** Confirm the reversal of a cancelled order. No replacement payment is requested.
- **M5 Repair shop.** Send the disputed bill to a specialist. Collection pauses.

The 24-hour grace period is a simulation parameter. The presenter advances it manually. Merchant advances and customer wallet credits are recorded separately, with a combined exposure cap per bill. **Reset all simulations** clears both the merchant journeys and S1–S6 history.

## Optional spoken notifications

1. Create a restricted user API key with **Text to Speech** access only. Use the ElevenLabs dashboard to pick a voice, then use **More actions → Copy voice ID** in My Voices. The app sends that ID directly to the speech endpoint.
2. Set `ELEVENLABS_API_KEY` and `ELEVENLABS_VOICE_ID` in the root `.env`. Leave `ELEVENLABS_LANGUAGES` empty while testing. Resolve AI uses one voice with Eleven v4 for all three languages.
3. With `REPLAY=0`, run S1 (Hindi), S2 (English), and S6 (Gujarati). After their notifications appear, run `.\.venv\Scripts\python.exe -m backend.voice` to generate audio for the current notifications. The command lists the language and filename of each MP3 in `backend/audio_cache`.
4. Listen to the samples and set `ELEVENLABS_LANGUAGES` to the comma-separated codes that sound clear, for example `en,hi,gu`. Restart the backend. Offline replay serves cached audio when the notification text and voice match.

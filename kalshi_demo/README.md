# Kalshi Demo connection check

This one-shot job verifies an Ed25519 or RSA key from Kalshi Demo by signing a balance request.
It exits after printing a status line and requires no persistent volume. It
prints no balance, credential or response body. The only destination is the
official demo API. The production and paper workers are independent of this
job.

## Northflank configuration

1. Build a separate image from this branch using the repository root as the
   Docker build context and `kalshi_demo/Dockerfile` as the Dockerfile path.
2. Configure a manual job using that image. Name it `kalshi-demo-check`.
   Leave schedules and triggers off. The image already defines the command.
3. In the job's private runtime settings, set `KALSHI_DEMO_KEY_ID` to the demo
   key ID. Add the demo private key as a secret file mounted at
   `/secrets/kalshi-demo.pem`. Set `KALSHI_DEMO_KEY_FILE` to that path.
4. Run the job once. A successful job prints **Kalshi Demo connection
   verified.** The job uses virtual account authentication and does not
   submit or cancel orders.

If a host lacks a private writable secret mount, run locally from the repository
root with a safely stored PEM file and the same environment variables, using
`python -B -m kalshi_demo.check`. Install `requests` and `cryptography` in the
environment first.

The next separate integration check will exercise demo order placement and
cancellation. No production credential is needed here.

## One virtual order and cancellation

For the separate order test, select the updated build and set its command
arguments to `order-test`. Leave the Docker entrypoint intact. With no
arguments the image still runs only the credential check.

This explicit command selects an active XRP 15-minute market in **Kalshi Demo**
and submits one post-only, 1¢ YES limit order for one virtual contract. It
requests cancellation immediately, with a 30-second exchange expiry as a
fallback, and checks the final fill and remaining quantity using the exchange's
order record. It makes at most one submission per run. It never retries a
submission. A resting order may fill before its cancellation reaches the
exchange. The test logs the demo ticker, client order ID and final status, and
does not print keys or balances.

Run this test once. If the log says the submission or final state was
unconfirmed, inspect the Demo account's order history before rerunning.
Production execution remains separate.

### Diagnose a rejected order

Run `order-diagnose` as the CMD override for a read-only check. It selects the
Demo XRP market and reports its exchange index and whether that index has
enough virtual cash for the test. It submits no order. The regular order test
uses the same per-index balance check before sending an order and logs the
exchange's structured rejection code when available. It cannot move funds
between indexes.

### Fund the Demo XRP index for the order test

For a manually requested run, set the CMD override to `fund-order-test`.
If XRP exchange index 2 has less than 2¢ available and Demo index 0 has
at least $1, this command requests a single $1.00 virtual transfer from
index 0 to index 2 within the same Demo Predictions account. It uses a
fixed transfer ID to handle repeated submissions without creating another
transfer for this test. It waits to observe the XRP balance before
attempting the one-contract order test. If XRP already has enough virtual
cash, it skips the transfer. No transfer or order is sent to production.

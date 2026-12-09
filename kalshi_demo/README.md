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

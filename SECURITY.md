# Security

## Report a problem

Please do not open a public issue. Use "Report a vulnerability" on the Security tab of the
repository. Say what you did, what happened, and which version you used.

Only the latest release gets fixes. This is a project by one person, so there is no guaranteed
response time.

## What to know before you run it

- The API has **no login**. `pitwall serve` and `compose.yaml` listen on your own computer only.
  Anybody who can reach the port can start simulations and downloads, so do not put it on the
  internet as it is.
- Fitted models are kept as Python pickle files in the data folder. Reading a pickle can run code:
  never use a data folder from somebody you do not trust.
- The optional FastF1 source reads your F1TV login from environment variables. Nothing here stores or
  logs it.

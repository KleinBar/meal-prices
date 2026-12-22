# Daily supermarket prices

Every morning a GitHub Action downloads the price files that Israeli chains publish by law (Food Law, price transparency),
keeps the products a meal-planning app needs (Shufersal and Carrefour online shops), checks the result and publishes `docs/prices.json` on GitHub Pages.
If the checks fail, the previous file stays online.

Run locally: `python pipeline/publish_prices.py --out docs/prices.json`

Shufersal is updated by the GitHub Action. Carrefour blocks GitHub's servers, so a job on the owner's Mac updates the Carrefour part (`--chains carrefour`).

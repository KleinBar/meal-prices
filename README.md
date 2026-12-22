# Daily supermarket prices

Every morning a GitHub Action downloads the price files that Israeli chains publish by law (Food Law, price transparency),
keeps the products a meal-planning app needs, checks the result and publishes `docs/prices.json` on GitHub Pages.
If the checks fail, the previous file stays online.

Run locally: `python pipeline/publish_prices.py --out docs/prices.json`

The GitHub Action updates every chain except Carrefour, which blocks GitHub's servers: a job on the owner's Mac updates the Carrefour part (`--chains carrefour`).
Prices are those of the online shop (Shufersal, Carrefour, Victory) or of one large branch (Rami Levi, Yohananof, Osher Ad).

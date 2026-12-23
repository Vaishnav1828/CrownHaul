# Hosting CrownHaul for free

After this one-time setup nothing runs on your laptop, and every push to `main` updates the live site.

| Part | Runs on | Address |
| --- | --- | --- |
| Website | GitHub Pages | `https://vaishnav1828.github.io/CrownHaul/` |
| API | Render, free plan | `https://crownhaul-api.onrender.com` (Render shows the exact one) |
| Database | Oracle Cloud, Always Free Autonomous Database | no public page |

GitHub Pages only serves static files, so the API and the database need their own hosts.

## 1. Create the database (Oracle Cloud)

1. Sign up at <https://www.oracle.com/cloud/free/>. Choose a home region near you, such as Mumbai or Hyderabad.
2. Open **Oracle AI Database → Autonomous AI Database** and create one. Turn on **Always Free**, choose **Transaction Processing** and version **26ai**, and set an ADMIN password.
3. On the database's page, edit **Access control list** and use **Add my IP address**, so your laptop can connect.
4. Edit **Mutual TLS (mTLS) authentication** and clear **Require mutual TLS**. It can only be turned off once the access control list is on.
5. Open **Database Actions → SQL** and create the CrownHaul user, with a password of your own:

   ```sql
   CREATE USER crownhaul IDENTIFIED BY "choose-a-strong-Password1";
   GRANT CONNECT, RESOURCE, CREATE VIEW, CREATE MATERIALIZED VIEW TO crownhaul;
   ALTER USER crownhaul QUOTA UNLIMITED ON DATA;
   ```

6. Open **Database connection**, set **TLS authentication** to **TLS**, and copy the connection string that ends in `_tp`. It starts with `(description=`.

## 2. Load the data (once, from your laptop)

Put these in `.env`, keeping a copy of the old file if you still want the local database. The connection string goes on one line, in single quotes:

```
CROWNHAUL_DB_USER=crownhaul
CROWNHAUL_DB_PASSWORD=<the crownhaul password from step 1>
CROWNHAUL_DB_DSN='(description=...)'
CROWNHAUL_ADMIN_PASSWORD=<a private password for the admin login>
```

Then run:

```bash
pip install -r requirements.txt
python test_connection.py
python -m scripts.setup_database
```

Setup refuses to use the demo password for the admin account on a hosted database, because that password is public in this repository. The customer and vendor demo logins keep it, so visitors can try the site.

## 3. Start the API (Render)

1. Sign up at <https://render.com> with GitHub.
2. Choose **New → Blueprint** and connect this repository. Render reads `render.yaml`.
3. Enter the `CROWNHAUL_DB_PASSWORD` and `CROWNHAUL_DB_DSN` it asks for (the same values as in `.env`, without the quotes) and deploy.
4. On the service's page, open **Connect → Outbound** and copy the address ranges. Add them to the database's access control list from step 1 as **CIDR block** entries.
5. Open `https://<your-service>.onrender.com/api/categories`. It should list the product categories.

## 4. Publish the website (GitHub)

1. In the repository, open **Settings → Pages** and set **Source** to **GitHub Actions**.
2. Open **Settings → Secrets and variables → Actions → Variables** and add `API_BASE_URL` with the Render address, such as `https://crownhaul-api.onrender.com` (no slash at the end).
3. Open **Actions → Publish website** and choose **Run workflow**.

The site is then at <https://vaishnav1828.github.io/CrownHaul/>.

## Limits of the free plans

- Render stops the API after 15 minutes without visitors. The next visit takes about a minute to start it, and the site says so.
- Oracle stops the database after 7 days without use. Press **Start** on its page to bring it back with its data. A database left stopped or inactive for 90 days in total may be deleted. Running steps 2 and 3 again rebuilds it.
- The free database allows 30 sessions, so `render.yaml` limits the API to 8.
- Anyone can use the demo logins, so visitors can place orders and change demo stock. To reset, run `python -m scripts.setup_database --reset`. This deletes everything in the database and reloads the sample data.

## If something fails

| What you see | Likely cause |
| --- | --- |
| "Database service is unavailable" | The database is stopped, or Render's address ranges are missing from the access control list |
| `test_connection.py` cannot connect | Your laptop's IP address changed; add it to the access control list again |
| The page loads but has no products, and the browser console mentions CORS | `CROWNHAUL_CORS_ORIGINS` in Render is not exactly `https://vaishnav1828.github.io` |
| "Publish website" is skipped | The `API_BASE_URL` variable is missing |

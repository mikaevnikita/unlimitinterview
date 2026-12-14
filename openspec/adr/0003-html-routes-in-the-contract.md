# The service serves its own pages; the contract describes the HTML routes

The operations screen is rendered by the service itself (Jinja2, owner's choice in shape) instead
of a separate web app calling a JSON API. `api/openapi.yaml` still lists every route — the pages
(`text/html`), the two form posts (`application/x-www-form-urlencoded`) with their fields and
status codes, `/health` and `/ready` — so the routes, statuses and form fields are approved before
code and checked by tests. Successful form posts answer `303 See Other` back to the complaint page
(post/redirect/get); refusals re-render the page with the message and a 4xx status.

## Considered Options

- A JSON API plus a single-page app: a second component, a generated client and UI tests;
  rejected as more than the task needs.

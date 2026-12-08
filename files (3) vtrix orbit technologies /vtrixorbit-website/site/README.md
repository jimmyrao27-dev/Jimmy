# VtrixOrbit Technologies website (HTML + Python)

Folder layout:
  app.py                  Flask backend (enquiry API, SQLite storage, admin export)
  templates/index.html    the 3D animated website (all CSS and JS inside)
  static/img/logo.png     logo
  requirements.txt  .env.example

Run:
  pip install -r requirements.txt
  python app.py            -> http://127.0.0.1:5000

Both forms (main contact form and Aasaan ERP form) post to /api/contact.
Enquiries are saved in SQLite. View them at /admin/enquiries?token=YOUR_ADMIN_TOKEN (add &format=csv to download).
Set ADMIN_TOKEN (and optionally SMTP_* settings for email alerts) as environment variables, see .env.example.
Production: gunicorn -w 2 -b 0.0.0.0:8000 app:app behind nginx with HTTPS.

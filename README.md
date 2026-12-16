# SkillBridge (Flask + MySQL)

## Run
1. `pip install -r requirements.txt`
2. Create the database in MySQL: `CREATE DATABASE skillbridge CHARACTER SET utf8mb4;`
3. Set your MySQL login in `config.py` (or env var `DATABASE_URL`, e.g. `mysql+pymysql://root:PASSWORD@localhost/skillbridge`)
4. `python app.py` then open http://127.0.0.1:5000  (tables and demo data are created automatically)

Quick test without MySQL: `DATABASE_URL=sqlite:///skillbridge.db python app.py`

## Demo logins
- Super Admin: sanjid@skillbridge.test / Admin@1234
- Admin: tawhid@skillbridge.test / Admin@1234
- Users: rahim@, ayesha@, karim@, nusrat@, fahim@, sadia@, tanvir@, rafi@ skillbridge.test / Pass@1234

## Notes
- Session cookie ends when the browser closes; idle logout after `IDLE_MINUTES` (default 30).
- Tawhid (Admin) can suspend/reactivate; only Sanjid (Super Admin) can delete users.
- Set `ADMIN_EMAIL` env var for the official admin contact.

## UI refresh (Netflix-inspired dark experience)
The interface has been refreshed with a cinematic dark theme, bold red accents, responsive navigation, a feature-led landing page, skill discovery tiles, clearer dashboard metrics, profile recommendation cards, match progress bars, and improved sign-in / registration screens. This is a visual and content-structure upgrade; the existing Flask routes, database models, authentication, matching rules, requests, messaging, and admin permissions are retained.

## Important implementation notes
- The matching score is rule-based (Python set intersection), not an AI/ML model.
- Chat is request/match-gated and uses normal form submissions/page reloads; it is not WebSocket real-time chat.
- Google Meet is shared as a link; the app does not host video calls.
- For production, replace demo credentials, set a strong `SECRET_KEY`, configure a production database, and run behind a production WSGI server. Do not use the demo accounts on a public deployment.


## Video Studio (YouTube-style learning videos)
- Signed-in users can upload MP4, WebM, MOV, and M4V tutorials (maximum request size: 250 MB).
- Each video has a title, description, category, creator, upload date, and view count.
- Users can search and filter the community video feed, watch videos in an HTML5 player, open the creator profile, and delete their own uploads. Super Admin can remove any video.
- Uploaded files are stored in `static/uploads/videos/`; video metadata is stored in the `video` database table. The table is created automatically by `db.create_all()` on startup.
- For production, configure a larger-capacity object storage/CDN and scan uploads for malware. This starter implementation stores files on the application server and is not a replacement for a large-scale video transcoding/streaming service.

## Run on Kali Linux (VS Code)
```bash
sudo apt update && sudo apt install -y python3 python3-venv python3-pip mariadb-server unzip
sudo systemctl start mariadb
sudo mariadb -e "CREATE DATABASE IF NOT EXISTS skillbridge CHARACTER SET utf8mb4; CREATE USER IF NOT EXISTS 'sb'@'localhost' IDENTIFIED BY 'sb12345'; GRANT ALL ON skillbridge.* TO 'sb'@'localhost'; FLUSH PRIVILEGES;"
python3 -m venv venv && source venv/bin/activate && pip install -r requirements.txt
export DATABASE_URL='mysql+pymysql://sb:sb12345@localhost/skillbridge?charset=utf8mb4'
python app.py      # open http://127.0.0.1:5000
```

# GitHub Manager Telegram Bot (v4)

## Folder structure
```
main.py            entry point (+ Koyeb health server)   ->  python main.py
core/              config, ui (small caps + blockquote), db (MongoDB), archive (DB channel), guards, jobs, state
github_api/        GitHub REST calls (client, repos, files, extras)
utils/             zips, net (safe download), spec (repo format parser)
handlers/          basic, repos, branches, files, history, extras, backup, admin, callbacks, messages
```

## Repo format (koi repo-selection nahi)
Har command me repo ka naam do: `repo` ya `owner/repo`. Optional `@branch` aur `:folder`.
`myrepo` • `myrepo@dev` • `myrepo:src/app` • `myrepo@dev:src/app`

Upload: ZIP/file bhejo, caption `myrepo | commit message`. Caption na ho to bot pooch leta hai.

## Setup
1. `pip install -r requirements.txt`
2. `.env.example` -> `.env` (ya Koyeb me Environment variables). Owner ID pata karne ke liye bot me `/myid`.
3. Private channel banao, bot ko admin banao, id `DB_CHANNEL_ID` me daalo. Bot me `/dbtest` (admin) se check.
4. `python main.py`

## Koyeb
- GitHub repo connect karo (Procfile / Dockerfile dono diye hain), service type **Web Service**.
- Env variables Koyeb dashboard me daalo (`.env` file upload mat karo).
- `PORT` Koyeb khud deta hai; bot us par health check answer karta hai.
- Disk temporary hoti hai, isliye saara data MongoDB me rakha gaya hai.

## Notes
- Heavy jobs (`/backup`, `/clone`, `/download`, bade upload): ek user = ek job, server par `GLOBAL_JOB_LIMIT`.
- `/maintenance on [msg]` (owner): normal users ko pause message dikhta hai, admins chala sakte hain.
- `/broadcast` (owner): text ya kisi message par reply (media bhi). Bhejne se pehle preview + confirm.
- `/backup all`: ZIP user ki chat me bhi aati hai aur owner ke DB channel me bhi save hoti hai (49MB tak).
- `/deleteme`: user data + channel copies (jitni delete ho sakein) hata deta hai.

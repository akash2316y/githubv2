"""Handler registration."""
from telegram.ext import CallbackQueryHandler, CommandHandler, MessageHandler, filters

from . import admin, backup, basic, branches, callbacks, extras, files, history, messages, repos


def register(app):
    commands = {
        # account / info
        "start": basic.start, "cmd": basic.cmd_list, "help": basic.cmd_list, "myid": basic.myid_cmd,
        "token": basic.token_cmd, "privacy": basic.privacy_cmd, "status": basic.status_cmd,
        "settings": basic.settings_cmd, "logout": basic.logout_cmd, "deleteme": basic.deleteme_cmd,
        "cancel": basic.cancel_cmd,
        # repos
        "repos": repos.repos_cmd, "new": repos.new_cmd, "fork": repos.fork_cmd, "clone": repos.clone_cmd,
        "rename": repos.rename_cmd, "visibility": repos.visibility_cmd, "archive": repos.archive_cmd,
        "unarchive": repos.unarchive_cmd, "archivelist": repos.archivelist_cmd,
        "transfer": repos.transfer_cmd, "delete": repos.delete_cmd,
        "collaborators": repos.collaborators_cmd, "invite": repos.invite_cmd,
        # branches
        "branch": branches.branch_cmd, "newbranch": branches.newbranch_cmd,
        # files
        "unzip": files.unzip_cmd, "fetch": files.fetch_cmd, "ls": files.ls_cmd, "get": files.get_cmd,
        "download": files.download_cmd, "edit": files.edit_cmd, "rm": files.rm_cmd, "mv": files.mv_cmd,
        "zip": files.zip_cmd,
        # history / backup / extras
        "undo": history.undo_cmd, "log": history.log_cmd, "history": history.history_cmd,
        "backup": backup.backup_cmd, "run": extras.run_cmd, "release": extras.release_cmd,
        "issue": extras.issue_cmd, "issues": extras.issues_cmd,
        # admin / owner
        "admins": admin.admins_cmd, "users": admin.users_cmd, "userstats": admin.userstats_cmd,
        "dbtest": basic.dbtest_cmd, "addadmin": admin.addadmin_cmd, "removeadmin": admin.removeadmin_cmd,
        "broadcast": admin.broadcast_cmd, "maintenance": admin.maintenance_cmd,
    }
    for name, fn in commands.items():
        app.add_handler(CommandHandler(name, fn))
    app.add_handler(CallbackQueryHandler(callbacks.cb_handler))
    app.add_handler(MessageHandler(filters.Document.ALL, messages.file_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, messages.text_handler))

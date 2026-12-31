from __future__ import annotations

from contextvars import ContextVar, Token
from typing import Any, Dict, Optional

from .config import load_config

SUPPORTED_LANGUAGES = ("ru", "en")

_REQUEST_LANG: ContextVar[str] = ContextVar("tg_request_lang", default="")


def normalize_lang(raw: Optional[str]) -> str:
    s = str(raw or "").strip().lower()
    if s == "en" or s.startswith("en-") or s.startswith("en_"):
        return "en"
    if s == "ru" or s.startswith("ru-") or s.startswith("ru_"):
        return "ru"
    return ""


def set_request_lang(raw: Optional[str]) -> Token[str]:
    return _REQUEST_LANG.set(normalize_lang(raw))


def reset_request_lang(token: Token[str]) -> None:
    _REQUEST_LANG.reset(token)


def get_lang(override: Optional[str] = None) -> str:
    ov = normalize_lang(override)
    if ov:
        return ov
    req = _REQUEST_LANG.get()
    if req:
        return req
    try:
        saved = normalize_lang(load_config().get("language"))
        if saved:
            return saved
    except Exception:
        pass
    return "ru"


def screenshots_topic_title(lang: Optional[str] = None) -> str:
    return "Screenshots" if get_lang(lang) == "en" else "Скриншоты"


def heavy_topic_title(lang: Optional[str] = None) -> str:
    return "📥 Files > 50 MB" if get_lang(lang) == "en" else "📥 Файлы более 50 МБ"


def screenshot_tag(lang: Optional[str] = None) -> str:
    return "#screenshot" if get_lang(lang) == "en" else "#скриншот"


def deleted_caption(lang: Optional[str] = None) -> str:
    return "🗑 Deleted" if get_lang(lang) == "en" else "🗑 Удалено"


STRINGS: Dict[str, Dict[str, str]] = {
    "ru": {
        # Install location warnings
        "warn_downloads": (
            "Программа запущена из папки «Загрузки». Перенесите всю папку Telegram Gallery в постоянное место "
            "(например, ~/Telegram-Gallery на Mac или C:\\Telegram-Gallery на Windows), чтобы не потерять кэш и базу при очистке «Загрузок»."
        ),
        "warn_cloud": (
            "Программа запущена из облачной папки (iCloud / OneDrive / Яндекс.Диск). Перенесите Telegram Gallery "
            "в обычную локальную папку на диске, иначе синхронизация облака может повредить базу данных."
        ),

        # Security / local-only guards
        "csrf_sec_fetch": "CSRF: запрещён кросс-сайтовый запрос (Sec-Fetch-Site).",
        "csrf_origin": "CSRF: запрещён запрос с внешнего источника (Origin).",
        "csrf_origin_null": "CSRF: запрещён запрос с Origin: null.",
        "csrf_bad_host": "CSRF: запрос с недопустимого адреса заблокирован.",
        "local_only": "{action} доступно только с компьютера, на котором запущен Telegram Gallery (localhost).",
        "action_default": "Это действие",
        "action_connect": "Подключение бота",
        "action_logout": "Отключение бота",
        "action_open_folder": "Открытие папок",
        "action_pick_folder": "Выбор папки на компьютере",
        "action_pick_files": "Выбор файлов на компьютере",
        "action_folder_upload": "Загрузка из папки на компьютере",
        "action_files_upload": "Загрузка выбранных файлов с компьютера",
        "action_restore": "Восстановление бэкапа базы",
        "action_purge_trash": "Окончательная очистка корзины",
        "action_copy_heavy": "Копирование файлов в буфер",
        "action_clear_heavy": "Очистка списка больших файлов",
        "action_regen_qr": "Сброс ключа доступа по Wi-Fi",
        "lan_qr_required": "Отсканируйте QR-код в окне «Телефон» на компьютере, чтобы открыть галерею по Wi-Fi.",

        # Folder picker & local folders
        "pick_folder_prompt": "Выберите папку с фото и видео",
        "pick_files_prompt": "Выберите фото и видео",
        "err_unknown_folder": "Неизвестная папка.",
        "err_open_folder": "Не удалось открыть папку: {err}",
        "err_pick_folder": "Не удалось открыть выбор папки: {err}",
        "err_pick_finder": "Не удалось открыть окно Finder.",
        "err_pick_explorer": "Не удалось открыть окно Проводника.",
        "err_pick_unsupported": "Нативный диалог выбора папки не поддерживается в этой системе.",
        "err_folder_not_found": "Выбранная папка не найдена.",
        "err_pick_folder_first": "Сначала выберите папку на компьютере.",
        "err_folder_empty": "В выбранной папке нет поддерживаемых фото и видео.",
        "err_unsupported_lang": "Поддерживаются только языки ru и en.",

        # Auth / bot connect errors
        "err_bot_connect_fallback": (
            "Не удалось подключить бота (проверьте интернет/VPN или напишите свежее сообщение "
            "«Привет» в чат вашей группы в Telegram и нажмите «Подключить» снова)."
        ),
        "err_bot_not_connected": "Сначала подключите бота.",
        "err_bot_disconnected": "Бот не подключён.",
        "err_token_empty": "Вставьте токен бота от @BotFather.",
        "err_token_invalid": "Неверный токен бота. Проверьте, что вы скопировали токен от @BotFather целиком без лишних пробелов.",
        "err_bot_private_only": (
            "Бот @{bot} видит только личку, но не группу. "
            "Напишите любое сообщение (например, «1») в чат вашей группы, а не в личку боту, и нажмите «Подключить» ещё раз."
        ),
        "err_bot_no_group": (
            "Бот @{bot} подключён, но пока не видит группу. "
            "Напишите любое сообщение (например, «1») в чат вашей группы и нажмите «Подключить» ещё раз — "
            "Telegram передаёт боту только свежие сообщения за последние 24 часа."
        ),
        "err_bot_check_chat": "Не удалось проверить чат {chat}: {err}",
        "err_bot_no_topics": (
            "Группа «{title}» найдена, но в ней не включены «Темы» (Форум)! "
            "Откройте настройки группы в Telegram → включите «Темы» → напишите слово «Привет» "
            "в чат группы (в тему General) и нажмите «Подключить» снова."
        ),
        "err_bot_check_rights": "Не удалось проверить права бота в группе «{title}»: {err}",
        "err_bot_not_admin": (
            "Бот @{bot} не назначен Администратором в группе «{title}»! "
            "Откройте настройки группы → Администраторы → добавьте @{bot} "
            "и включите права «Управление темами» и «Удаление сообщений»."
        ),
        "right_manage_topics": "«Управление темами»",
        "right_delete_messages": "«Удаление сообщений»",
        "err_bot_missing_rights": (
            "У бота @{bot} в группе «{title}» не хватает прав: {rights}. "
            "Включите эти права в настройках администратора бота и повторите."
        ),
        "err_bot_no_forum": "Не найдена подходящая супергруппа с включёнными темами.",
        "err_busy_reset_db": (
            "Нельзя очистить локальную базу, пока идёт загрузка или разбор тяжёлых файлов. "
            "Дождитесь завершения и попробуйте снова."
        ),
        "bot_display_name": "Бот @{bot}",

        # Telegram API / network / download errors
        "err_tg_413": "Telegram отклонил файл как слишком большой (HTTP 413, лимит 50 МБ)",
        "err_tg_http": "HTTP {status} от Telegram/прокси",
        "err_tg_bad_response": "Некорректный ответ (HTTP {status}): {body}",
        "err_tg_unexpected": "Неожиданный ответ Telegram API: {body}",
        "err_tg_api": "Ошибка Telegram Bot API",
        "err_create_topic_wait": "Пауза Telegram ({sec} сек) перед созданием темы «{title}»...",
        "err_create_topic_fail": "Не удалось создать тему «{title}» в Telegram: {err}",
        "err_upload_413_moved": "Telegram отклонил файл ({mb} МБ, HTTP 413) — перенесён в heavy_files/",
        "err_upload_413_queued": "Telegram отклонил файл ({mb} МБ, HTTP 413) — добавлен в очередь больших файлов (оригинал на месте)",
        "err_disk_full": "Недостаточно свободного места на диске компьютера.",
        "err_heavy_drive_offline": "Файлы недоступны — подключите внешний диск и попробуйте снова.",
        "err_copy_clipboard": "Не удалось скопировать файлы в буфер обмена: {err}",
        "err_copy_clipboard_unsupported": "Копирование файлов в буфер обмена не поддерживается в этой системе.",
        "err_too_large_short": ">50 МБ",
        "err_network_retries": "Сетевая ошибка после 5 попыток: {err}",
        "status_net_retry": "Сбой сети, повтор через {sec} сек ({name})...",
        "status_flood_wait": "Пауза по лимиту Telegram ({sec} сек)...",
        "err_file_over_20mb": (
            "Файл больше 20 МБ — Telegram не отдаёт скачивание таких файлов через браузер. "
            "Откройте оригинал напрямую в Telegram."
        ),
        "err_no_file_id": "file_id не найден в локальной базе.",
        "err_tg_reject_20mb": "Telegram отклонил скачивание (файл больше 20 МБ). Откройте оригинал в Telegram.",
        "err_wrong_bot_file": (
            "Этот файл был загружен другим ботом — Telegram не позволяет новому боту скачать его через API. "
            "Откройте оригинал напрямую в Telegram."
        ),
        "err_no_file_path": "Telegram не вернул ссылку на файл (возможно, он больше 20 МБ). Откройте в Telegram.",
        "err_tg_download": "Ошибка загрузки файла из Telegram: {err}",

        # Uploads & sync
        "status_ready": "Готов к работе",
        "status_heavy_ready": "Готов к разбору тяжёлых файлов (>50 МБ)",
        "err_empty_file_moved": "Пустой файл (0 байт) — перенесён в heavy_files/errors/",
        "err_empty_file_skipped": "Пустой файл (0 байт) — пропущен",
        "err_empty_file_short": "Пустой файл (0 байт)",
        "err_unsupported_file": "Неподдерживаемый формат файла (пропущен)",
        "err_too_large_queued": "Больше 50 МБ ({mb} МБ) — добавлен в очередь (оригинал на месте)",
        "err_too_large_moved": "Файл больше 50 МБ ({mb} МБ) — перенесён в heavy_files/",
        "err_too_large_limit": "Файл больше 50 МБ ({mb} МБ) — превышает лимит Telegram-бота",
        "err_too_large_web": "Файл {mb} МБ (>50 МБ) сохранён в heavy_files/ для разбора через тему «{topic}»",
        "upload_paused": "На паузе...",
        "upload_paused_progress": "На паузе ({done} из {total})",
        "upload_stopping": "Останавливаю загрузку...",
        "upload_starting_inbox": "Загружаю {total} файлов в {conc} потока...",
        "upload_starting_folder": "Загружаю {total} файлов из «{name}»...",
        "upload_progress": "Обработано {processed} из {total} ({name})",
        "upload_done": "Готово: загружено {done}, дублей {skipped}, ошибок {failed}",
        "upload_done_heavy": "Готово: загружено {done}, дублей {skipped}, ошибок {failed}, больших (>50 МБ): {heavy}",
        "upload_stopped": "Остановлено: загружено {done}, дублей {skipped}, ошибок {failed}",
        "upload_stopped_heavy": "Остановлено: загружено {done}, дублей {skipped}, ошибок {failed}, больших (>50 МБ): {heavy}",
        "sync_done_live_topics": "Готово: склеено Live Photo — {live}, убрано пустых папок — {topics}",
        "sync_done_live": "Готово: склеено Live Photo — {live}",
        "sync_done_topics": "Готово: убрано пустых папок — {topics}",
        "sync_done_clean": "Галерея актуальна — всё в порядке",
        "cloud_err_url": "Укажите корректный адрес сайта (например, https://my-cloud.workers.dev).",
        "cloud_err_https": "Адрес облачного сайта должен начинаться с https://",
        "cloud_err_network": "Не удалось связаться с сайтом: {err}",
        "cloud_err_not_configured": "Сначала вставьте адрес сайта Cloudflare и код подключения.",
        "cloud_sync_already_running": "Отправка на сайт уже идёт.",
        "cloud_sync_checking": "Проверяю, что уже отправлено на сайт…",
        "cloud_sync_pulling": "Забираю изменения со смартфона…",
        "cloud_sync_started": "Запускаю отправку на сайт…",
        "cloud_sync_topics": "Отправляю папки…",
        "cloud_sync_items": "Отправляю карточки фото: {done} из {total}",
        "cloud_sync_albums": "Отправляю альбомы…",
        "cloud_sync_thumbs": "Отправляю превью 400px: {done} из {total}",
        "cloud_sync_finalize": "Обновляю галерею на сайте…",
        "cloud_sync_up_to_date": "На сайте уже всё актуально!",
        "cloud_sync_done": "Готово! Отправлено карточек: {items}, превью: {thumbs}.",
        "cloud_sync_done_storage_full": "Карточки отправлены, но база превью 500 МБ заполнена ({done} из {total}) — остальные превью сайт возьмёт из Telegram.",
        "cloud_sync_stopped": "Остановлено ({done} из {total}). Прогресс сохранён — можно продолжить позже.",
        "cloud_sync_quota": "За сегодня отправлено {done} из {total} — дневной лимит бесплатного Cloudflare достигнут. Прогресс сохранён: завтра нажмите «Продолжить».",
        "heavy_webhook_conflict": "К этому боту подключён сайт на Cloudflare. Нажмите «Переключить на ПК и разобрать», чтобы временно передать бота компьютеру. После разбора вход по кнопке на сайте вернётся автоматически.",
        "heavy_restore_cloud_note": "Откройте ваш сайт на Cloudflare один раз, чтобы вернуть кнопки входа в Telegram.",
        "connect_webhook_note": "Бот был подключён к сайту на Cloudflare — откройте сайт один раз, чтобы вернуть подтверждение входа в боте.",

        # Heavy files (>50 MB)
        "heavy_empty": "Нет больших файлов (>50 МБ) в очереди",
        "heavy_intro": (
            "📥 Жду {count} больших файлов (>50 МБ).\n"
            "Вставьте их сюда и отправьте строго без сжатия (как файл) — бот сам разложит всё по папкам и месяцам."
        ),
        "heavy_waiting": "Жду файлы в теме «{topic}» (осталось {count})...",
        "heavy_stopped_left": "Разбор остановлен (осталось {pending})",
        "heavy_stopped": "Разбор больших файлов остановлен",
        "heavy_stopped_left_restore_cloud": "Разбор остановлен (осталось {pending}). Откройте сайт на Cloudflare один раз, чтобы вернуть кнопки входа.",
        "heavy_stopped_restore_cloud": "Разбор остановлен. Откройте сайт на Cloudflare один раз, чтобы вернуть кнопки входа.",
        "heavy_all_done": "✅ Все большие файлы разобраны!",
        "heavy_all_done_restore_cloud": "✅ Все большие файлы разобраны! Откройте ваш сайт на Cloudflare один раз, чтобы вернуть кнопки входа.",
        "heavy_progress": "Разобрано {done} из {total} (осталось {remaining})",
        "heavy_bot_compressed": "⚠️ Этот файл отправлен со сжатием! Удалите его и отправьте заново строго КАК ФАЙЛ (Без сжатия).",
        "heavy_bot_no_match": (
            "❓ Не нашёл этот файл в списке больших: «{name}» ({mb} МБ / {size} байт). "
            "Убедитесь, что он отправлен без сжатия."
        ),
        "heavy_bot_move_fail": "⚠️ Не удалось перенести «{name}» в «{topic}». Попробуйте отправить ещё раз.",
        "unnamed_file": "без имени",

        # Backup, restore, items, ZIP, albums
        "backup_caption": "💾 Бэкап базы Telegram Gallery ({stamp})",
        "err_restore_busy": "Нельзя восстановить базу, пока идёт загрузка или разбор тяжёлых файлов. Дождитесь завершения.",
        "err_backup_too_big": "Файл бэкапа слишком большой (лимит 256 МБ).",
        "err_empty_upload": "Выбран пустой файл.",
        "err_backup_unpacked_big": "Распакованный файл бэкапа слишком большой (лимит 512 МБ).",
        "err_backup_bad_gzip": "Повреждённый или неполный архив бэкапа (.db.gz). Скачайте файл заново из темы Backup.",
        "err_backup_unpack": "Не удалось распаковать архив бэкапа: {err}",
        "warn_backup_diff_chat": (
            "Внимание: этот бэкап создан для другой Telegram-группы! "
            "Ссылки и скачивание оригиналов могут не совпадать с текущей группой."
        ),
        "warn_backup_diff_bot": (
            "Внимание: этот бэкап создан с другим ботом. "
            "Скачивание старых оригиналов через нового бота недоступно в Telegram — используйте кнопку «Открыть в Telegram»."
        ),
        "err_backup_not_found": "Файл бэкапа не найден.",
        "err_backup_too_small": "Файл слишком маленький — это не база данных Telegram Gallery.",
        "err_invalid_backup": "Файл не является базой SQLite (выберите tg_cloud_backup_*.db.gz или .db).",
        "err_invalid_phone_backup": "Файл мобильного бэкапа повреждён или имеет неверный формат.",
        "err_backup_corrupt": "Файл базы данных повреждён (PRAGMA quick_check не пройден).",
        "err_backup_not_tg": "Это база SQLite, но не бэкап Telegram Gallery (нет таблиц items/topics).",
        "err_backup_items_cols": "Некорректная структура таблицы items (отсутствуют колонки: {cols}).",
        "err_backup_topics_cols": "Некорректная структура таблицы topics (отсутствуют колонки: {cols}).",
        "err_backup_unsafe_thumb": "Бэкап содержит небезопасный путь миниатюры (thumb_path) и отклонён.",
        "err_backup_unsafe_hd": "Бэкап содержит небезопасный путь миниатюры (hd_thumb_path) и отклонён.",
        "err_backup_unsafe_heavy": "Бэкап содержит небезопасный путь миниатюры в heavy_pending и отклонён.",
        "err_backup_read": "Не удалось прочитать файл базы данных: {err}",
        "err_bad_thumb_name": "Некорректное имя миниатюры",
        "err_bad_thumb_path": "Некорректный путь миниатюры",
        "err_thumb_not_found": "Миниатюра не найдена",
        "err_file_not_found": "Файл не найден",
        "err_no_files_selected": "Не выбраны файлы",
        "err_all_over_20mb": "Все выбранные файлы больше 20 МБ — их можно скачать напрямую из Telegram.",
        "err_zip_build": "Ошибка сборки ZIP: {err}",
        "err_zip_empty": "Не удалось скачать выбранные файлы (возможно, они больше 20 МБ).",
        "err_zip_partial_fail": "Не удалось скачать все файлы в ZIP (сбой на «{name}», ошибок: {failed} из {total}). Проверьте интернет и повторите.",
        "err_zip_job_not_found": "Задача сборки ZIP не найдена или устарела.",
        "err_zip_not_ready": "ZIP ещё собирается — подождите пару секунд.",
        "err_web_file_over_4gb": "Файл превышает максимальный лимит Telegram (4 ГБ).",
        "err_album_empty": "Название альбома не может быть пустым",
    },
    "en": {
        # Install location warnings
        "warn_downloads": (
            "Telegram Gallery was launched from the Downloads folder. Move the entire Telegram Gallery folder to a permanent location "
            "(e.g., ~/Telegram-Gallery on Mac or C:\\Telegram-Gallery on Windows) so your thumbnails and database aren't lost when clearing Downloads."
        ),
        "warn_cloud": (
            "Telegram Gallery was launched from a cloud-synced folder (iCloud / OneDrive / Yandex Disk). Move Telegram Gallery "
            "to a regular local folder on your drive so cloud sync doesn't corrupt the SQLite database."
        ),

        # Security / local-only guards
        "csrf_sec_fetch": "CSRF: cross-site request blocked (Sec-Fetch-Site).",
        "csrf_origin": "CSRF: external origin request blocked (Origin).",
        "csrf_origin_null": "CSRF: request with Origin: null blocked.",
        "csrf_bad_host": "CSRF: request with an untrusted Host header was blocked.",
        "local_only": "{action} is only available on the computer running Telegram Gallery (localhost).",
        "action_default": "This action",
        "action_connect": "Connecting the bot",
        "action_logout": "Disconnecting the bot",
        "action_open_folder": "Opening folders",
        "action_pick_folder": "Choosing a folder on the computer",
        "action_pick_files": "Choosing files on the computer",
        "action_folder_upload": "Uploading from a computer folder",
        "action_files_upload": "Uploading selected files from the computer",
        "action_restore": "Restoring a database backup",
        "action_purge_trash": "Permanently emptying Trash",
        "action_copy_heavy": "Copying files to clipboard",
        "action_clear_heavy": "Clearing the large-file queue",
        "action_regen_qr": "Resetting the Wi-Fi access key",
        "lan_qr_required": "Scan the QR code in the “Phone” window on your computer to open the gallery over Wi-Fi.",

        # Folder picker & local folders
        "pick_folder_prompt": "Choose a folder with photos and videos",
        "pick_files_prompt": "Choose photos and videos",
        "err_unknown_folder": "Unknown folder.",
        "err_open_folder": "Could not open folder: {err}",
        "err_pick_folder": "Could not open folder picker: {err}",
        "err_pick_finder": "Could not open Finder dialog.",
        "err_pick_explorer": "Could not open File Explorer dialog.",
        "err_pick_unsupported": "Native folder picker is not supported on this operating system.",
        "err_folder_not_found": "Selected folder was not found.",
        "err_pick_folder_first": "Choose a folder on your computer first.",
        "err_folder_empty": "No supported photos or videos were found in the selected folder.",
        "err_unsupported_lang": "Only 'ru' and 'en' languages are supported.",

        # Auth / bot connect errors
        "err_bot_connect_fallback": (
            "Could not connect the bot (check your internet/VPN or send a fresh message like "
            "“Hello” in your Telegram group and click Connect again)."
        ),
        "err_bot_not_connected": "Connect a Telegram bot first.",
        "err_bot_disconnected": "Bot is not connected.",
        "err_token_empty": "Paste the bot token from @BotFather.",
        "err_token_invalid": "Invalid bot token. Make sure you copied the full token from @BotFather without extra spaces.",
        "err_bot_private_only": (
            "Bot @{bot} only sees a private chat, not your group. "
            "Send any message (e.g., “1”) in your Telegram group chat — not in a DM to the bot — and click Connect again."
        ),
        "err_bot_no_group": (
            "Bot @{bot} is connected, but does not see your group yet. "
            "Send any message (e.g., “1”) in your Telegram group chat and click Connect again — "
            "Telegram only delivers recent messages from the last 24 hours."
        ),
        "err_bot_check_chat": "Could not verify chat {chat}: {err}",
        "err_bot_no_topics": (
            "Found group “{title}”, but Topics (Forum mode) are not enabled! "
            "Open group settings in Telegram → enable Topics → send “Hello” "
            "in the group chat (General topic) and click Connect again."
        ),
        "err_bot_check_rights": "Could not verify bot permissions in “{title}”: {err}",
        "err_bot_not_admin": (
            "Bot @{bot} is not an Admin in “{title}”! "
            "Open group settings → Administrators → add @{bot} "
            "and enable “Manage Topics” and “Delete Messages”."
        ),
        "right_manage_topics": "“Manage Topics”",
        "right_delete_messages": "“Delete Messages”",
        "err_bot_missing_rights": (
            "Bot @{bot} in “{title}” is missing required permissions: {rights}. "
            "Enable them in the bot's admin settings and try again."
        ),
        "err_bot_no_forum": "No suitable private supergroup with Topics enabled was found.",
        "err_busy_reset_db": (
            "Cannot clear the local database while an upload or large-file sorting is in progress. "
            "Wait until it finishes and try again."
        ),
        "bot_display_name": "Bot @{bot}",

        # Telegram API / network / download errors
        "err_tg_413": "Telegram rejected the file as too large (HTTP 413, 50 MB limit)",
        "err_tg_http": "HTTP {status} from Telegram/proxy",
        "err_tg_bad_response": "Invalid response (HTTP {status}): {body}",
        "err_tg_unexpected": "Unexpected Telegram API response: {body}",
        "err_tg_api": "Telegram Bot API error",
        "err_create_topic_wait": "Telegram rate limit ({sec}s) before creating “{title}”...",
        "err_create_topic_fail": "Could not create topic “{title}” in Telegram: {err}",
        "err_upload_413_moved": "Telegram rejected file ({mb} MB, HTTP 413) — moved to heavy_files/",
        "err_upload_413_queued": "Telegram rejected file ({mb} MB, HTTP 413) — added to large-file queue (original untouched)",
        "err_disk_full": "Not enough free disk space on your computer.",
        "err_heavy_drive_offline": "Files are unavailable — reconnect your external drive and try again.",
        "err_copy_clipboard": "Could not copy files to clipboard: {err}",
        "err_copy_clipboard_unsupported": "Copying files to clipboard is not supported on this OS.",
        "err_too_large_short": ">50 MB",
        "err_network_retries": "Network error after 5 attempts: {err}",
        "status_net_retry": "Network hiccup, retrying in {sec}s ({name})...",
        "status_flood_wait": "Waiting for Telegram rate limit ({sec}s)...",
        "err_file_over_20mb": (
            "This file is over 20 MB — Telegram does not allow direct browser downloads via a bot. "
            "Open the original directly in Telegram."
        ),
        "err_no_file_id": "file_id was not found in the local database.",
        "err_tg_reject_20mb": "Telegram rejected the download (file is over 20 MB). Open the original in Telegram.",
        "err_wrong_bot_file": (
            "This file was uploaded by a different bot — Telegram does not let a new bot download it via API. "
            "Open the original directly in Telegram."
        ),
        "err_no_file_path": "Telegram did not return a download link (file may be over 20 MB). Open in Telegram.",
        "err_tg_download": "Error downloading file from Telegram: {err}",

        # Uploads & sync
        "status_ready": "Ready",
        "status_heavy_ready": "Ready to sort large files (>50 MB)",
        "err_empty_file_moved": "Empty file (0 bytes) — moved to heavy_files/errors/",
        "err_empty_file_skipped": "Empty file (0 bytes) — skipped",
        "err_empty_file_short": "Empty file (0 bytes)",
        "err_unsupported_file": "Unsupported file format (skipped)",
        "err_too_large_queued": "Over 50 MB ({mb} MB) — added to queue (original untouched)",
        "err_too_large_moved": "File is over 50 MB ({mb} MB) — moved to heavy_files/",
        "err_too_large_limit": "File is over 50 MB ({mb} MB) — exceeds Telegram bot upload limit",
        "err_too_large_web": "File ({mb} MB, >50 MB) saved to heavy_files/ for sorting via “{topic}”",
        "upload_paused": "Paused...",
        "upload_paused_progress": "Paused ({done} of {total})",
        "upload_stopping": "Stopping upload...",
        "upload_starting_inbox": "Uploading {total} files ({conc} workers)...",
        "upload_starting_folder": "Uploading {total} files from “{name}”...",
        "upload_progress": "Processed {processed} of {total} ({name})",
        "upload_done": "Done: uploaded {done}, duplicates {skipped}, errors {failed}",
        "upload_done_heavy": "Done: uploaded {done}, duplicates {skipped}, errors {failed}, large (>50 MB): {heavy}",
        "upload_stopped": "Stopped: uploaded {done}, duplicates {skipped}, errors {failed}",
        "upload_stopped_heavy": "Stopped: uploaded {done}, duplicates {skipped}, errors {failed}, large (>50 MB): {heavy}",
        "sync_done_live_topics": "Done: paired {live} Live Photos, removed {topics} empty folders",
        "sync_done_live": "Done: paired {live} Live Photos",
        "sync_done_topics": "Done: removed {topics} empty folders",
        "sync_done_clean": "Library is up to date",
        "cloud_err_url": "Enter a valid site URL (for example, https://my-cloud.workers.dev).",
        "cloud_err_https": "Cloud site URL must start with https://",
        "cloud_err_network": "Could not reach the site: {err}",
        "cloud_err_not_configured": "Paste your Cloudflare site URL and connection code first.",
        "cloud_sync_already_running": "Sync to site is already running.",
        "cloud_sync_checking": "Checking what is already on the site…",
        "cloud_sync_pulling": "Fetching edits from your phone…",
        "cloud_sync_started": "Starting sync to site…",
        "cloud_sync_topics": "Sending folders…",
        "cloud_sync_items": "Sending photo records: {done} of {total}",
        "cloud_sync_albums": "Sending albums…",
        "cloud_sync_thumbs": "Sending 400px previews: {done} of {total}",
        "cloud_sync_finalize": "Refreshing gallery on the site…",
        "cloud_sync_up_to_date": "Your site is already up to date!",
        "cloud_sync_done": "Done! Records sent: {items}, previews: {thumbs}.",
        "cloud_sync_done_storage_full": "Records sent, but the 500 MB preview DB is full ({done} of {total}) — remaining previews will load from Telegram.",
        "cloud_sync_stopped": "Stopped ({done} of {total}). Progress is saved — resume anytime.",
        "cloud_sync_quota": "Sent {done} of {total} today — free Cloudflare daily limit reached. Progress is saved: click Resume tomorrow.",
        "heavy_webhook_conflict": "Your Cloudflare site is using this bot. Click “Switch to PC & sort” to temporarily move the bot to this computer. Once done, login buttons on your site will resume automatically.",
        "heavy_restore_cloud_note": "Open your Cloudflare site once to restore Telegram login buttons.",
        "connect_webhook_note": "This bot was linked to a Cloudflare site — open the site once to restore Telegram login confirmations.",

        # Heavy files (>50 MB)
        "heavy_empty": "No large files (>50 MB) in the queue",
        "heavy_intro": (
            "📥 Ready for {count} large file(s) (>50 MB).\n"
            "Paste them here and send strictly without compression (as File) — the bot will sort them into folders and months automatically."
        ),
        "heavy_waiting": "Waiting for files in “{topic}” ({count} remaining)...",
        "heavy_stopped_left": "Sorting stopped ({pending} remaining)",
        "heavy_stopped": "Large-file sorting stopped",
        "heavy_stopped_left_restore_cloud": "Sorting stopped ({pending} remaining). Open your Cloudflare site once to restore login buttons.",
        "heavy_stopped_restore_cloud": "Sorting stopped. Open your Cloudflare site once to restore login buttons.",
        "heavy_all_done": "✅ All large files sorted!",
        "heavy_all_done_restore_cloud": "✅ All large files sorted! Open your Cloudflare site once to restore login buttons.",
        "heavy_progress": "Sorted {done} of {total} ({remaining} remaining)",
        "heavy_bot_compressed": "⚠️ This file was sent compressed! Delete it and resend strictly AS A FILE (Without compression).",
        "heavy_bot_no_match": (
            "❓ No match found in the large-file queue for “{name}” ({mb} MB / {size} bytes). "
            "Make sure it was sent without compression."
        ),
        "heavy_bot_move_fail": "⚠️ Could not move “{name}” to “{topic}”. Please try sending it again.",
        "unnamed_file": "unnamed",

        # Backup, restore, items, ZIP, albums
        "backup_caption": "💾 Telegram Gallery database backup ({stamp})",
        "err_restore_busy": "Cannot restore the database while an upload or large-file sorting is running. Wait until it finishes.",
        "err_backup_too_big": "Backup file is too large (256 MB limit).",
        "err_empty_upload": "Selected file is empty.",
        "err_backup_unpacked_big": "Unpacked backup file is too large (512 MB limit).",
        "err_backup_bad_gzip": "Corrupted or incomplete backup archive (.db.gz). Download the file again from the Backup topic.",
        "err_backup_unpack": "Could not unpack backup archive: {err}",
        "warn_backup_diff_chat": (
            "Warning: this backup was created for a different Telegram group! "
            "Links and original downloads may not match the current group."
        ),
        "warn_backup_diff_bot": (
            "Warning: this backup was created with a different bot. "
            "Downloading old originals through a new bot is blocked by Telegram — use “Open in Telegram”."
        ),
        "err_backup_not_found": "Backup file not found.",
        "err_backup_too_small": "File is too small — not a Telegram Gallery database.",
        "err_invalid_backup": "This file is not a valid SQLite database (choose tg_cloud_backup_*.db.gz or .db).",
        "err_invalid_phone_backup": "Phone backup file is corrupted or has an invalid format.",
        "err_backup_corrupt": "Database file is corrupted (PRAGMA quick_check failed).",
        "err_backup_not_tg": "This is a SQLite database, but not a Telegram Gallery backup (missing items/topics tables).",
        "err_backup_items_cols": "Invalid items table schema (missing columns: {cols}).",
        "err_backup_topics_cols": "Invalid topics table schema (missing columns: {cols}).",
        "err_backup_unsafe_thumb": "Backup contains an unsafe thumbnail path (thumb_path) and was rejected.",
        "err_backup_unsafe_hd": "Backup contains an unsafe thumbnail path (hd_thumb_path) and was rejected.",
        "err_backup_unsafe_heavy": "Backup contains an unsafe thumbnail path in heavy_pending and was rejected.",
        "err_backup_read": "Could not read database file: {err}",
        "err_bad_thumb_name": "Invalid thumbnail filename",
        "err_bad_thumb_path": "Invalid thumbnail path",
        "err_thumb_not_found": "Thumbnail not found",
        "err_file_not_found": "File not found",
        "err_no_files_selected": "No files selected",
        "err_all_over_20mb": "All selected files are over 20 MB — download them directly from Telegram.",
        "err_zip_build": "Error building ZIP: {err}",
        "err_zip_empty": "Could not download the selected files (they may be larger than 20 MB).",
        "err_zip_partial_fail": "Could not download all files into ZIP (failed on “{name}”, {failed} of {total} failed). Check your connection and try again.",
        "err_zip_job_not_found": "ZIP build task was not found or has expired.",
        "err_zip_not_ready": "ZIP archive is still being prepared — please wait a moment.",
        "err_web_file_over_4gb": "File exceeds Telegram's maximum size limit (4 GB).",
        "err_album_empty": "Album name cannot be empty",
    },
}


def bt(key: str, lang: Optional[str] = None, **kwargs: Any) -> str:
    code = get_lang(lang)
    tmpl = STRINGS.get(code, STRINGS["ru"]).get(key) or STRINGS["ru"].get(key, key)
    if kwargs:
        try:
            return tmpl.format(**kwargs)
        except Exception:
            return tmpl
    return tmpl

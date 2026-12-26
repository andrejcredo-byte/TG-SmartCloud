/* TG SmartCloud lightweight i18n (RU / EN, zero dependencies) */
(function (global) {
  "use strict";

  const MONTHS = {
    ru: [
      "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
      "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь",
    ],
    en: [
      "January", "February", "March", "April", "May", "June",
      "July", "August", "September", "October", "November", "December",
    ],
  };

  const DICT = {
    ru: {
      // Auth screen
      "auth.subtitle": "Личная галерея в Telegram",
      "auth.stepsTitle": "Настройка Telegram за 2 минуты:",
      "auth.step1": 'Откройте <a href="https://t.me/BotFather" target="_blank" rel="noopener noreferrer">@BotFather</a> → <code>/newbot</code> → скопируйте токен.',
      "auth.step2": 'Создайте <b>новую приватную группу</b>, сразу добавьте туда <code>@вашего_бота</code> и в настройках группы включите <b>«Темы»</b>.',
      "auth.step3": 'Назначьте бота <b>админом</b> с правами <b>«Управление темами»</b> и <b>«Удаление сообщений»</b>.',
      "auth.step4": 'Напишите в чат группы любое сообщение — например, <code>Привет</code> или <code>1</code>.',
      "auth.step5": 'Вставьте токен ниже и нажмите <b>«Подключить»</b>.',
      "auth.tokenLabel": "Токен бота от @BotFather",
      "auth.connectBtn": "Подключить бота и открыть галерею",
      "auth.connecting": "Проверяю бота и права...",
      "auth.tokenRequired": "Вставьте токен бота от @BotFather.",
      "auth.connectFailed": "Не удалось связаться с программой TG SmartCloud. Проверьте, что окно запуска не закрыто.",
      "auth.connected": "Подключено",
      "common.feedback": "Обратная связь",

      // Switch group / bot modal
      "switch.titleGroup": "Подключение новой группы",
      "switch.titleBot": "Смена токена бота",
      "switch.resetGroupBtn": "Очистить локальный список и подключить новую группу",
      "switch.resetBotBtn": "Очистить локальную базу и начать заново",
      "switch.resetDefaultBtn": "Очистить локальный список и подключить",
      "switch.keepBtn": "Оставить текущую базу и сменить бота",
      "switch.descGroup": "Вы подключаете новую группу <b>«{chat}»</b>.<br/><br/>Очистить локальный список прошлой группы на этом компьютере ({count} записей), чтобы две галереи не перемешались?<br/><br/><b>Ваши фото в старой группе Telegram НЕ удалятся</b> (а копия старой локальной базы на всякий случай сохранится в <code>data/old_databases/</code>).",
      "switch.descBot": "Вы подключаете другого бота (<b>@{bot}</b>) к той же группе «{chat}».<br/><br/><b>Важно:</b> в Telegram файлы привязаны к тому боту, который их загружал, поэтому старые фото ({count} шт.) не смогут скачиваться новым ботом — лучше вернуть токен прежнего бота или очистить локальный список (копия старой базы сохранится в <code>data/old_databases/</code>).",
      "logout.confirm": "Выйти из галереи на этом устройстве?",
      "logout.title": "Выйти",
      "logout.confirmBtn": "Выйти",
      "logout.err": "Не удалось выйти",

      // Navigation & sidebar
      "nav.all": "Медиатека",
      "nav.favorites": "Избранное",
      "nav.photos": "Фото",
      "nav.videos": "Видео",
      "nav.screenshots": "Скриншоты",
      "nav.places": "Места",
      "nav.placesFull": "Места на карте",
      "nav.similar": "Похожие",
      "nav.similarFull": "Похожие фото",
      "nav.trash": "Недавно удалённые",
      "nav.albums": "Альбомы",
      "nav.createAlbumTitle": "Создать альбом",
      "nav.topics": "Папки в Telegram",
      "nav.topicsEmpty": "Папки появятся после загрузки",
      "nav.collections": "Коллекции",
      "nav.mediaTypes": "Типы медиа",
      "nav.switchBot": "Выйти",
      "nav.allYears": "Все годы",

      // Topbar & mobile menu
      "search.placeholder": "Поиск по имени, #тегу, дате или камере",
      "search.mobilePlaceholder": "Имя, #тег, дата или камера",
      "topbar.zoomTitle": "Размер плиток",
      "topbar.select": "Выбрать",
      "topbar.done": "Готово",
      "topbar.upload": "Загрузить",
      "topbar.phone": "Телефон",
      "topbar.phoneTitle": "Открыть на телефоне и подключить ПК",
      "topbar.syncTitle": "Обновить / Склеить Live Photo и убрать пустые папки",
      "mobile.back": "Назад",
      "mobile.more": "Ещё",
      "mobile.search": "Поиск (имя, #тег, дата)",
      "mobile.gridSize": "Размер сетки",
      "mobile.colsLarge": "Крупно",
      "mobile.colsMedium": "Средне",
      "mobile.colsSmall": "Мелко",
      "mobile.language": "Язык",
      "mobile.backupCache": "Бэкап и кэш",
      "mobile.refresh": "Обновить медиатеку",
      "mobile.newAlbumBtn": "+ Альбом",
      "mobile.firstAlbumBtn": "Создать первый альбом",
      "mobile.albumPlaceholder": "Альбом",

      // Banners
      "banner.wifi": "<b>Доступ по домашнему Wi-Fi:</b> галерея работает без пароля внутри вашей домашней сети, чтобы телефон открывался в один клик. Не запускайте программу в общественном Wi-Fi (кафе, отели, аэропорты).",
      "banner.gotIt": "Понятно",
      "banner.hide": "Скрыть",
      "banner.installWarnPrefix": "⚠️ Важно о папке программы:",
      "banner.uploading": "Загрузка...",
      "banner.deleting": "Удаляю...",
      "banner.movingTrash": "Перемещаю в корзину…",
      "banner.purgingTrash": "Удаляю навсегда из Telegram...",
      "banner.pause": "Пауза",
      "banner.resume": "Продолжить",
      "banner.stop": "Остановить",
      "banner.stopping": "Останавливаю...",
      "banner.stopConfirmTitle": "Остановить загрузку?",
      "banner.stopConfirmMsg": "Уже загруженные файлы останутся в галерее и Telegram. При повторном запуске они пропустятся автоматически.",
      "banner.stopConfirmBtn": "Остановить",
      "banner.stoppedToast": "Останавливаю загрузку…",
      "banner.heavyWaiting": "Жду тяжёлые файлы (>49 МБ)...",
      "gallery.loadingMore": "Загружаю ещё...",

      // Places map
      "map.styleAria": "Стиль карты",
      "map.dark": "Тёмная",
      "map.standard": "Карта",
      "map.satellite": "Спутник",
      "map.emptyTitle": "Пока нет фото с геолокацией",
      "map.emptyDesc": "Как только вы загрузите фото с геолокацией (снятые на телефон с включённым GPS), они сами появятся на карте.",
      "map.offlineToast": "Подложка карты недоступна офлайн — точки с вашими фото на карте всё равно открываются.",
      "map.offlineTitle": "Карта недоступна офлайн",

      // Batch bar & context menu
      "batch.download": "Скачать",
      "batch.toAlbum": "В альбом",
      "batch.removeFromAlbum": "Убрать из альбома",
      "album.removedFromAlbum": "Убрано из альбома: {files}",
      "batch.tag": "# Тег",
      "batch.deleteTitle": "В корзину (24 ч)",
      "batch.cancelTitle": "Отмена",
      "ctx.selected": "Выбрано: {count}",
      "ctx.downloadCount": "Скачать ({count})",
      "ctx.downloadZip": "Скачать ZIP-архивом",
      "ctx.fileFallback": "Файл",
      "ctx.downloadOrig": "Скачать оригинал",
      "ctx.unfav": "Убрать из избранного",
      "ctx.fav": "В избранное",
      "ctx.addToAlbum": "Добавить в альбом…",
      "ctx.removeFromAlbum": "Убрать из альбома",
      "ctx.downloadAlbum": "Скачать альбом",
      "ctx.albumInfo": "Информация об альбоме",
      "ctx.deleteAlbum": "Удалить альбом",
      "album.emptyDownload": "В этом альбоме пока нет файлов",
      "album.infoFiles": "Файлов: {total} (фото: {photos}, видео: {videos})",
      "album.infoSize": "Общий размер: {size}",
      "album.infoLarge": "Файлов > 20 МБ (открываются в Telegram): {count}",
      "album.infoPeriod": "Период съёмки: {from} — {to}",
      "album.infoEmpty": "Альбом пустой — в нём пока нет фотографий и видео.",
      "album.deleteConfirm": "Удалить альбом «{name}»? Сами фото останутся в медиатеке.",
      "album.deleted": "Альбом удалён",
      "ctx.addTag": "Добавить #тег…",
      "ctx.info": "Информация",
      "ctx.keepHideCount": "Оставить и скрыть ({count})",
      "ctx.keepHideOne": "Оставить (скрыть из похожих)",
      "ctx.trashCount": "В корзину ({count})",
      "ctx.trashOne": "В корзину (24 ч)",

      // Upload modal
      "upload.titlePc": "Загрузить",
      "upload.titlePhone": "Загрузить с телефона",
      "upload.folderTitle": "Выбрать папку на компьютере",
      "upload.folderDesc": "Выберите папку с фото и видео — полоса прогресса с паузой и остановкой появится вверху галереи. <b>Оригиналы останутся на месте.</b>",
      "upload.folderSafe": "Оригиналы останутся на месте",
      "upload.pickBtn": "Выбрать папку…",
      "upload.pickingBtn": "Выбираю папку…",
      "upload.pickOtherBtn": "Другая папка",
      "upload.startBtn": "Начать загрузку",
      "upload.folderNoneFound": "Поддерживаемых фото и видео не найдено",
      "upload.folderFound": "Найдено фото и видео: {count}",
      "upload.folderFoundHeavy": "Найдено фото и видео: {count} (из них {heavy} тяжелее 49 МБ — останутся на месте, загрузите вставкой в Telegram)",
      "upload.folderSkipped": "Пропущено других файлов: {count} ({exts})",
      "upload.folderSkippedPlain": "Пропущено других файлов: {count}",
      "upload.preserveFolders": "Сохранить папки как альбомы и темы в Telegram",
      "upload.folderAlbumsPreview": "Альбомы и темы ({count}): {list}",
      "upload.folderAlbumsMore": " и ещё {n}",
      "upload.folderAlreadyRunning": "Загрузка уже идёт — дождитесь завершения текущей задачи.",
      "upload.folderStarted": "Начата загрузка из «{name}» (оригиналы останутся на месте)",
      "upload.folderPickErr": "Не удалось выбрать папку",
      "upload.folderStartErr": "Не удалось начать загрузку папки",
      "upload.inboxTitle": "Папка <code>inbox/</code>",
      "upload.inboxQueue": "В очереди:",
      "upload.inboxHint": "После загрузки файлы переносятся в <code>uploaded/</code>, а &gt;49 МБ — в <code>heavy_files/</code>.",
      "upload.inboxStartBtn": "Загрузить всё из inbox/",
      "upload.inboxOpenBtn": "Открыть inbox/",
      "upload.inboxOpenTitle": "Открыть папку inbox/ на компьютере",
      "upload.heavyTitle": "Большие файлы (более 50 МБ)",
      "upload.heavyDesc": "Оригиналы остаются на месте — память компьютера не тратится. Включите разбор, скопируйте файлы кнопкой и вставьте в тему <b>«{topic}»</b> без сжатия.",
      "upload.heavyHintMac": "В Telegram откройте тему <b>«{topic}»</b> → нажмите <b>⌘V</b> → <b>•••</b> → <b>Без сжатия</b> → Отправить. Следующую партию можно копировать сразу, не дожидаясь загрузки.",
      "upload.heavyHintWin": "В Telegram откройте тему <b>«{topic}»</b> → нажмите <b>Ctrl+V</b> → снимите галочку сжатия (<b>как файл</b>) → Отправить. Следующую партию можно копировать сразу, не дожидаясь загрузки.",
      "upload.heavyLastEvent": "Последний файл: {name}",
      "upload.heavyPrepareBtn": "Подготовить и включить разбор",
      "upload.heavyPreparingBtn": "Подготовка...",
      "upload.heavyRunningBtn": "Идёт разбор...",
      "upload.heavyCopyAllBtn": "📋 Скопировать файлы ({count})",
      "upload.heavyCopyBatchBtn": "📋 Скопировать {start}–{end} из {total}",
      "upload.heavyCopyingBtn": "Копирую...",
      "upload.heavyCopyAgainBtn": "📋 Скопировать оставшиеся ({count})",
      "upload.heavyAllCopiedNote": "Все файлы скопированы — Telegram догружает их в фоне, можно не ждать.",
      "upload.heavyCopiedToastMac": "Скопировано {count} шт. В Telegram откройте «{topic}» → ⌘V → ••• → Без сжатия.",
      "upload.heavyCopiedToastWin": "Скопировано {count} шт. В Telegram откройте «{topic}» → Ctrl+V → отправьте как файл.",
      "upload.heavyWarnOffline": "Недоступно файлов: {count} — подключите внешний диск",
      "upload.heavyWarnOver2gb": "Файлов больше 2 ГБ: {count} — для отправки нужен Telegram Premium",
      "upload.heavyWarnOver4gb": "Файлов больше 4 ГБ: {count} — Telegram не принимает файлы крупнее 4 ГБ",
      "upload.heavyStopBtn": "Остановить",
      "upload.heavyOpenBtn": "Открыть heavy_files/",
      "upload.heavyOpenTitle": "Открыть папку heavy_files/ на компьютере",
      "upload.heavyClearBtn": "Очистить список",
      "upload.heavyClearTitle": "Убрать внешние файлы из списка (оригиналы на диске останутся)",
      "upload.heavyClearedToast": "Список очищен (оригиналы на диске не тронуты)",
      "upload.heavyEmptyToast": "Нет больших файлов (>49 МБ) в очереди.",
      "upload.heavyReadyToast": "Готово ({count} шт.)! Нажмите «Скопировать» и вставьте в тему «{topic}» без сжатия.",
      "upload.phoneDropTitle": "Выбрать фото и видео с телефона",
      "upload.phoneDropSub": "Оригиналы без сжатия (HEIC, RAW, JPG, PNG, MOV, MP4). Не блокируйте экран телефона во время отправки.",
      "upload.directUploading": "Загружаю {idx} из {total}: {name}...",
      "upload.directDone": "Готово: {parts}",
      "upload.directPartOk": "загружено {n}",
      "upload.directPartSkip": "пропущено/дублей {n}",
      "upload.directPartHeavy": "больших (>49 МБ): {n}",
      "upload.directPartErr": "ошибок {n}",

      // Backup & Cache modal
      "backup.title": "Бэкап и кэш",
      "backup.footerTitle": "Открыть бэкап и кэш",
      "backup.shortNone": "Бэкап: ещё не создан",
      "backup.shortAt": "Бэкап: {date}",
      "backup.modalNone": "Последний бэкап: ещё не создан (отправится автоматически после загрузки)",
      "backup.modalAt": "Последний бэкап: {date}",
      "backup.todayAt": "сегодня в {time}",
      "backup.yesterdayAt": "вчера в {time}",
      "backup.dateAt": "{date} в {time}",
      "backup.nowBtn": "Бэкап базы в Telegram",
      "backup.savingBtn": "Сохраняю...",
      "backup.doneBtn": "Готово ({file})",
      "backup.restoreBtn": "Восстановить из бэкапа",
      "backup.openTgBtn": "Открыть Backup в Telegram",
      "backup.restoringBtn": "Восстанавливаю...",
      "backup.clearCacheBtn": "Очистить кэш видео",
      "backup.clearingCacheBtn": "Очищаю...",
      "backup.cacheCleared": "Кэш видео очищен (освобождено {size})",
      "backup.hint": "После загрузки копия каталога (~1–5 МБ, без самих фото и видео) автоматически сохраняется в тему <b>Backup</b>. Чтобы перенести галерею на другой компьютер, скачайте последний файл <code>.db.gz</code> из темы <b>Backup</b> и выберите его выше.",
      "backup.cacheSize": "Кэш на диске: превью — {thumbs} • видео — {videos}",
      "ocr.title": "Apple Vision OCR (macOS)",
      "ocr.desc": "Распознаёт текст на скриншотах и фото локально для поиска",
      "ocr.startBtn": "Распознать текст (OCR)",
      "ocr.runningBtn": "Идёт OCR...",
      "ocr.stopBtn": "Остановить",
      "upload.titleCloud": "Загрузить в облако",
      "upload.dropTitleCloud": "Выберите фото или видео",
      "upload.dropSubCloud": "Отправится в Telegram (до 49 МБ)",
      "cloud.authSub": "Укажите ваш номер телефона, привязанный к Telegram. На него придёт запрос на подтверждение входа.",
      "cloud.country": "Страна",
      "cloud.countryPh": "Выберите страну",
      "cloud.phone": "Номер телефона",
      "cloud.codePh": "Код",
      "cloud.phonePh": "Номер телефона",
      "cloud.continueBtn": "Продолжить",
      "cloud.checking": "Проверяю...",
      "cloud.waitTitle": "Подтвердите вход в Telegram",
      "cloud.waitDesc": "Бот отправил запрос в Telegram. Нажмите <b>«Разрешить вход»</b> ({time}).",
      "cloud.cancelBtn": "Отмена",
      "cloud.errDial": "Выберите страну или введите код страны.",
      "cloud.errPhone": "Введите полный номер телефона.",
      "cloud.errDenied": "Вход отклонён в Telegram.",
      "cloud.errExpired": "Время ожидания истекло. Попробуйте снова.",
      "view.modeLabel": "Вид галереи",
      "view.modeDays": "По дням",
      "view.modeGrid": "Лента",
      "backup.restoreConfirm": "Заменить текущую локальную галерею ({count} файлов) данными из бэкапа «{file}»?\n\nКопия текущей базы на всякий случай сохранится в data/old_databases/.",
      "backup.restoreTitle": "Восстановить из бэкапа",
      "backup.restoreConfirmBtn": "Восстановить",
      "backup.restoringToast": "Восстанавливаю галерею из бэкапа...",
      "backup.restoredWarn": "Восстановлено {count} файлов. {warn}",
      "backup.restoredOk": "Галерея восстановлена: {count} файлов! Миниатюры докачаются автоматически.",
      "backup.restoreErr": "Не удалось восстановить бэкап",

      // QR modal
      "qr.title": "Открыть на телефоне",
      "cloud.syncCardTitle": "Подключение программы на ПК",
      "cloud.syncCardHint": "Вставьте адрес сайта и код ниже в локальную программу на компьютере, чтобы перенести туда ваши фото и превью.",
      "cloud.siteUrlLabel": "Адрес сайта",
      "cloud.syncTokenLabel": "Код подключения",
      "cloud.copyBtn": "Копировать",
      "cloud.copied": "Скопировано!",
      "cloud.regenTokenBtn": "Новый код",
      "cloud.regenConfirm": "Старый код перестанет работать на ПК. Создать новый код?",
      "cloud.fixWebhookBtn": "Проверить бота",
      "cloud.webhookOk": "✅ Бот для входа подключён",
      "cloud.webhookErr": "⚠️ Не удалось подключить бота",
      "qr.tabIp": "Wi-Fi IP",
      "qr.tabMdns": "Адрес .local (Mac + iPhone)",
      "qr.selectIpAria": "Выберите Wi-Fi IP",
      "qr.hints": '<div><b>iPhone (Safari):</b> «Поделиться → На экран «Домой»» — откроется как полноценное приложение.</div><div style="margin-top:6px;"><b>Android (Chrome):</b> «Меню → Установить приложение» или «Добавить на гл. экран».</div><div style="margin-top:6px;"><b>Безопасность:</b> сайт защищён входом по номеру телефона и подтверждением в вашем Telegram-боте — посторонние по ссылке ничего не увидят.</div>',

      // Telegram fallback modal & Lightbox & Info sheet
      "tg.title": "Открыть в Telegram",
      "tg.openBtn": "Перейти к сообщению в Telegram",
      "tg.openShort": "Открыть в Telegram",
      "tg.missing": "Не удалось открыть ссылку автоматически. Найдите этот файл вручную в вашей группе Telegram.",
      "tg.over20Desc": "{name}{size} больше 20 МБ — Telegram не отдаёт такие файлы напрямую в браузер. Откройте оригинал в вашей группе Telegram:",
      "tg.listHint": "Откройте каждый файл в Telegram ({count} шт.):",
      "tg.over20Toast": "Файл больше 20 МБ — откройте оригинал в группе Telegram.",
      "tg.thisFile": "Этот файл",
      "lb.tgTitle": "Открыть оригинал в Telegram (если видео не играет в браузере или файл больше 20 МБ)",
      "lb.favTitle": "В избранное",
      "lb.infoTitle": "Информация",
      "lb.original": "Оригинал",
      "lb.deleteTitle": "Переместить в корзину (24 ч)",
      "lb.closeTitle": "Закрыть",
      "lb.over20Overlay": "Файл больше 20 МБ — откройте оригинал в Telegram",
      "lb.videoCodecOverlay": "Браузер не смог воспроизвести этот видеокодек (например, iPhone HEVC на Windows) или файл недоступен. Откройте оригинал в Telegram:",
      "lb.videoOver20Overlay": "Видео {size} больше 20 МБ — Telegram не отдаёт его напрямую в браузер. Откройте оригинал в Telegram:",
      "lb.previewHint": " • превью (Оригинал — кнопка сверху)",
      "lb.loadingOriginal": " • загрузка оригинала…",
      "lb.originalLoaded": " • оригинал",
      "lb.livePlayErr": "Не удалось воспроизвести Live Photo в браузере — откройте оригинал кнопкой «Telegram».",
      "lb.liveVideoErr": "Браузер не смог проиграть ролик Live Photo — попробуйте кнопку «Telegram».",
      "lb.videoBadge": "Видео",
      "info.date": "Дата съёмки",
      "info.size": "Размер и формат",
      "info.camera": "Камера / Устройство",
      "info.cameraUnknown": "Не указана",
      "info.topic": "Папка в Telegram",
      "info.mapBtn": "Открыть точку съёмки на OpenStreetMap",
      "info.tgBtn": "Показать сообщение в Telegram",
      "info.galleryBtn": "Показать в галерее",
      "info.tagsLabel": "Хэштеги",
      "info.tagsPlaceholder": "#отпуск #семья",
      "info.saveBtn": "Сохранить",
      "info.savedBtn": "Сохранено",
      "info.saveTagsErr": "Ошибка сохранения тегов: {err}",

      // Stories / Memories
      "memories.title": "В этот день в прошлые годы",
      "story.pauseTitle": "Пауза / Продолжить (Пробел)",
      "story.downloadTitle": "Скачать оригинал",
      "story.prevTitle": "Назад",
      "story.nextTitle": "Вперёд",
      "story.sub": "{date} • {idx} из {total}{years}",
      "story.yearCounter": " • {cur}/{all} г.",
      "story.videoPlayErr": "Браузер не смог воспроизвести видео — откройте оригинал в Telegram:",
      "story.videoOver20": "Видео {size} больше 20 МБ. Откройте оригинал в Telegram:",

      // Empty states
      "empty.title": "Здесь пока пусто",
      "empty.mainDesc": "Загрузите новые фото и видео или отправьте библиотеку сюда из локальной программы на компьютере.",
      "empty.uploadBtn": "Загрузить фото",
      "empty.restoreBtn": "Восстановить галерею из бэкапа",
      "empty.restoreHint": "Переустановили программу, а в группе уже есть фото? <b>Сначала восстановите бэкап</b> — скачайте последний <code>tg_cloud_backup_*.db.gz</code> из темы <b>Backup</b> в Telegram, чтобы всё вернулось без дублей.",
      "empty.searchDesc": "По запросу ничего не нашлось. Попробуйте другое слово, дату или #тег.",
      "empty.albumDesc": "В этом альбоме пока нет фото и видео.",
      "empty.genericDesc": "Здесь пока нет фото и видео.",
      "date.none": "Без даты",

      // Trash screen
      "trash.loading": "Загружаю корзину...",
      "trash.heading": "Недавно удалённые ({count})",
      "trash.restoreAllBtn": "Восстановить все",
      "trash.purgeAllBtn": "Очистить корзину",
      "trash.info": "Фото хранятся здесь <b>24 часа</b> (либо удаляются сразу кнопкой «Очистить корзину»). Пока они в корзине, их оригиналы ещё лежат в ваших темах в Telegram — так удаление и восстановление работают мгновенно.",
      "trash.emptyTitle": "Корзина пуста",
      "trash.emptyDesc": "Удалённые фото и видео появятся здесь и будут храниться 24 часа перед окончательным удалением из Telegram.",
      "trash.soon": "скоро удалится",
      "trash.hoursLeft": "осталось ~{h} ч",
      "trash.restoreOne": "Вернуть",
      "trash.restoreOneTitle": "Восстановить",
      "trash.purgeOne": "Удалить",
      "trash.purgeOneTitle": "Удалить навсегда из Telegram",
      "trash.purgeTitle": "Удалить навсегда?",
      "trash.purgeConfirmBtn": "Удалить навсегда",
      "trash.purgeAllConfirm": "Удалить навсегда {files} из Telegram и галереи? Это действие нельзя отменить.",
      "trash.purgeOneConfirm": "Удалить этот файл навсегда из Telegram? Это действие нельзя отменить.",
      "trash.purgedPartial": "Удалено из галереи: {purged}. Telegram не дал удалить {failed} старых сообщений — откройте их в группе вручную.",
      "trash.purgedOver48": "Очищено {files} (старые сообщения старше 48 часов заменены пустой заглушкой в Telegram).",
      "trash.purgedOk": "Удалено навсегда из Telegram: {files}",
      "trash.purgeErr": "Ошибка очистки корзины: {err}",
      "trash.restoredAll": "Все файлы восстановлены в галерею",
      "trash.restoredOne": "Файл восстановлен в галерею",
      "trash.restoreErr": "Ошибка восстановления: {err}",
      "trash.moveConfirmOne": "Переместить «{name}» в «Недавно удалённые» на 24 часа?",
      "trash.moveConfirmMany": "Переместить {files} в «Недавно удалённые» на 24 часа?",
      "trash.moveTitle": "В «Недавно удалённые»",
      "trash.movedOne": "Перемещено в «Недавно удалённые» на 24 ч",
      "trash.movedMany": "Перемещено в «Недавно удалённые» на 24 ч ({files})",
      "trash.deleteErr": "Ошибка при удалении: {err}",

      // Similar / Duplicates screen
      "sim.searchingTitle": "Ищу похожие фото и дубли…",
      "sim.searchingDesc": "Сравниваю превью снимков",
      "sim.modeStrict": "Дубли",
      "sim.modeStrictTitle": "Только почти одинаковые копии",
      "sim.modeStrictDesc": "Почти одинаковые копии и случайные дубликаты",
      "sim.modeNormal": "Серии",
      "sim.modeNormalTitle": "Несколько кадров подряд одной сцены",
      "sim.modeNormalDesc": "Серийная съёмка — несколько кадров подряд одной сцены",
      "sim.modeWide": "Похожие",
      "sim.modeWideTitle": "Близкие по сюжету и ракурсу кадры",
      "sim.modeWideDesc": "Близкие по сюжету и ракурсу кадры (в пределах 30 мин)",
      "sim.inclScreenshots": " • включая скриншоты",
      "sim.modeAria": "Точность поиска похожих",
      "sim.summary": "Найдено {groups} серий • {copies}{more}",
      "sim.summaryMore": " + ещё",
      "sim.selectAllCopies": "Выделить все копии ({count})",
      "sim.emptyTitle": "Похожих серий не найдено",
      "sim.emptyDesc": "Попробуйте переключить режим на <b>«Серии»</b> или <b>«Похожие»</b> сверху.",
      "sim.batchDoneTitle": "Текущая пачка разобрана",
      "sim.batchDoneMore": "В базе есть ещё похожие серии — нажмите кнопку ниже.",
      "sim.batchDoneEnd": "В этом режиме больше дублей не осталось.",
      "sim.nextBatchBtn": "Проверить следующую пачку",
      "sim.groupTitle": "Серия из {count} фото • {date}",
      "sim.keepAllBtn": "Оставить все",
      "sim.keepAllTitle": "Оставить все фото и больше не показывать эту серию",
      "sim.deleteCopiesBtn": "Удалить {copies}",
      "sim.bestBadge": "ЛУЧШЕЕ",

      // Albums, tags, downloads, dialogs
      "album.newPrompt": "Придумайте название нового альбома:",
      "album.newTitle": "Новый альбом",
      "album.newPlaceholder": "Например, Отпуск 2025 или Документы",
      "album.createBtn": "Создать",
      "album.createErr": "Ошибка создания альбома: {err}",
      "album.emptyAddPrompt": "Альбомов пока нет. Введите название нового альбома:",
      "album.addTitle": "Добавить в альбом",
      "album.addPlaceholder": "Например, Отпуск 2025",
      "album.createAddBtn": "Создать и добавить",
      "album.pickPrompt": "Выберите альбом для {files} или введите название нового:",
      "album.pickPlaceholder": "Или название нового альбома...",
      "album.addedToast": "Добавлено в альбом «{name}»",
      "album.err": "Ошибка альбома: {err}",
      "tag.promptOne": "Введите хэштег для фото:",
      "tag.promptMany": "Введите хэштег для {files}:",
      "tag.title": "Добавить хэштег",
      "tag.placeholder": "#отпуск",
      "tag.err": "Ошибка сохранения тега: {err}",
      "dl.iphoneToast": "На iPhone оригинал сохраняется в «Файлы → Загрузки» — оттуда нажмите «Поделиться → Сохранить в Фото».",
      "dl.allOver20": "Все выбранные файлы ({count} шт.) больше 20 МБ — откройте их напрямую в группе Telegram:",
      "dl.zipFailed": "Не удалось собрать ZIP",
      "dl.zipSkipped": "ZIP скачан, но {count} файл(ов) больше 20 МБ пропущены — откройте их напрямую в Telegram:",
      "dl.zipErr": "Ошибка ZIP: {err}",
      "dl.zipPrepTitle": "Готовлю ZIP-архив: {done} из {total}",
      "dl.zipPrepMeta": "Скачано {size}",
      "dl.zipPrepMetaSkip": "Скачано {size} • пропущено >20 МБ: {skipped}",
      "dl.zipCancelBtn": "Отмена",
      "dl.zipCancelled": "Сборка ZIP отменена",
      "dl.zipStarted": "Скачивание ZIP началось ({files})",
      "dl.zipCloudLimit": "Слишком большой объём для одного архива в браузере ({size}) — выделите меньше файлов за раз",
      "dl.downloading": "Скачиваю...",
      "dl.preparing": "Готовлю ({count})...",
      "dl.partialOver20": "{count} файл(ов) из выбранных больше 20 МБ — их можно скачать прямо в Telegram:",
      "dl.err": "Ошибка скачивания: {err}",
      "dialog.confirmTitle": "Подтверждение",
      "dialog.confirmBtn": "Подтвердить",
      "dialog.ok": "ОК",
      "dialog.cancel": "Отмена",
      "dialog.promptTitle": "Введите значение",
      "err.http": "Ошибка {status}",
      "err.generic": "Ошибка: {err}",
      "err.title": "Ошибка",
      "err.action": "Ошибка выполнения действия",
      "err.fav": "Ошибка избранного: {err}",
      "err.sync": "Ошибка обновления: {err}",
      "stats.summary": "{files} • {size}",

      // Plurals
      "pl.file_one": "{n} файл",
      "pl.file_few": "{n} файла",
      "pl.file_many": "{n} файлов",
      "pl.copy_one": "{n} копию",
      "pl.copy_few": "{n} копии",
      "pl.copy_many": "{n} копий",
      "pl.yearAgo_one": "{n} год назад",
      "pl.yearAgo_few": "{n} года назад",
      "pl.yearAgo_many": "{n} лет назад",
    },

    en: {
      // Auth screen
      "auth.subtitle": "Personal photo gallery powered by Telegram",
      "auth.stepsTitle": "2-minute Telegram setup:",
      "auth.step1": 'Open <a href="https://t.me/BotFather" target="_blank" rel="noopener noreferrer">@BotFather</a> → send <code>/newbot</code> → copy the bot token.',
      "auth.step2": 'Create a <b>new private group</b>, add <code>@your_bot</code> right away, and turn on <b>Topics</b> in group settings.',
      "auth.step3": 'Make the bot an <b>Admin</b> with <b>Manage Topics</b> and <b>Delete Messages</b> permissions.',
      "auth.step4": 'Send any message in the group chat — for example, <code>Hello</code> or <code>1</code>.',
      "auth.step5": 'Paste the token below and click <b>Connect</b>.',
      "auth.tokenLabel": "Bot token from @BotFather",
      "auth.connectBtn": "Connect bot and open gallery",
      "auth.connecting": "Checking bot and permissions...",
      "auth.tokenRequired": "Paste the bot token from @BotFather.",
      "auth.connectFailed": "Could not reach TG SmartCloud. Make sure the launcher window is still open.",
      "auth.connected": "Connected",
      "common.feedback": "Feedback",

      // Switch group / bot modal
      "switch.titleGroup": "Connect a new group",
      "switch.titleBot": "Switch bot token",
      "switch.resetGroupBtn": "Clear local library and connect new group",
      "switch.resetBotBtn": "Clear local database and start fresh",
      "switch.resetDefaultBtn": "Clear local library and connect",
      "switch.keepBtn": "Keep current database and switch bot",
      "switch.descGroup": "You are connecting a new group <b>“{chat}”</b>.<br/><br/>Clear the local index from the previous group on this computer ({count} items) so the two galleries don't mix?<br/><br/><b>Your photos in the old Telegram group will NOT be deleted</b> (a backup of the old local database is saved in <code>data/old_databases/</code>).",
      "switch.descBot": "You are connecting a different bot (<b>@{bot}</b>) to the same group “{chat}”.<br/><br/><b>Important:</b> Telegram ties file access to the bot that uploaded them, so older items ({count}) cannot be downloaded by a different bot. Use your previous bot token or clear the local library (a backup is kept in <code>data/old_databases/</code>).",
      "logout.confirm": "Sign out of the gallery on this device?",
      "logout.title": "Sign out",
      "logout.confirmBtn": "Sign out",
      "logout.err": "Could not sign out",

      // Navigation & sidebar
      "nav.all": "Library",
      "nav.favorites": "Favorites",
      "nav.photos": "Photos",
      "nav.videos": "Videos",
      "nav.screenshots": "Screenshots",
      "nav.places": "Places",
      "nav.placesFull": "Places",
      "nav.similar": "Similar",
      "nav.similarFull": "Similar Photos",
      "nav.trash": "Recently Deleted",
      "nav.albums": "Albums",
      "nav.createAlbumTitle": "New album",
      "nav.topics": "Telegram Folders",
      "nav.topicsEmpty": "Folders will appear after upload",
      "nav.collections": "Collections",
      "nav.mediaTypes": "Media Types",
      "nav.switchBot": "Sign out",
      "nav.allYears": "All Years",

      // Topbar & mobile menu
      "search.placeholder": "Search by name, #tag, date, or camera",
      "search.mobilePlaceholder": "Name, #tag, date, or camera",
      "topbar.zoomTitle": "Grid size",
      "topbar.select": "Select",
      "topbar.done": "Done",
      "topbar.upload": "Upload",
      "topbar.phone": "Phone",
      "topbar.phoneTitle": "Open on your phone & connect PC",
      "topbar.syncTitle": "Refresh / Pair Live Photos and remove empty folders",
      "mobile.back": "Back",
      "mobile.more": "More",
      "mobile.search": "Search (name, #tag, date)",
      "mobile.gridSize": "Grid size",
      "mobile.colsLarge": "Large",
      "mobile.colsMedium": "Medium",
      "mobile.colsSmall": "Small",
      "mobile.language": "Language",
      "mobile.backupCache": "Backup & Cache",
      "mobile.refresh": "Refresh library",
      "mobile.newAlbumBtn": "+ Album",
      "mobile.firstAlbumBtn": "Create your first album",
      "mobile.albumPlaceholder": "Album",

      // Banners
      "banner.wifi": "<b>Home Wi-Fi access:</b> the gallery opens without a password on your home network so your phone connects in one tap. Do not run it on public Wi-Fi (cafes, hotels, airports).",
      "banner.gotIt": "Got it",
      "banner.hide": "Hide",
      "banner.installWarnPrefix": "⚠️ Important about the app folder:",
      "banner.uploading": "Uploading...",
      "banner.deleting": "Deleting...",
      "banner.movingTrash": "Moving to Recently Deleted…",
      "banner.purgingTrash": "Deleting permanently from Telegram...",
      "banner.pause": "Pause",
      "banner.resume": "Resume",
      "banner.stop": "Stop",
      "banner.stopping": "Stopping...",
      "banner.stopConfirmTitle": "Stop upload?",
      "banner.stopConfirmMsg": "Already uploaded files will stay safely in your gallery and Telegram. Running the upload again later will skip them automatically.",
      "banner.stopConfirmBtn": "Stop",
      "banner.stoppedToast": "Stopping upload…",
      "banner.heavyWaiting": "Waiting for large files (>49 MB)...",
      "gallery.loadingMore": "Loading more...",

      // Places map
      "map.styleAria": "Map style",
      "map.dark": "Dark",
      "map.standard": "Map",
      "map.satellite": "Satellite",
      "map.emptyTitle": "No geotagged photos yet",
      "map.emptyDesc": "Once you upload photos taken with GPS location enabled, they will automatically appear on this map.",
      "map.offlineToast": "Map tiles are unavailable offline — your photo pins still open normally.",
      "map.offlineTitle": "Map unavailable offline",

      // Batch bar & context menu
      "batch.download": "Download",
      "batch.toAlbum": "Add to Album",
      "batch.removeFromAlbum": "Remove from Album",
      "album.removedFromAlbum": "Removed from album: {files}",
      "batch.tag": "# Tag",
      "batch.deleteTitle": "Move to Trash (24h)",
      "batch.cancelTitle": "Cancel",
      "ctx.selected": "Selected: {count}",
      "ctx.downloadCount": "Download ({count})",
      "ctx.downloadZip": "Download as ZIP",
      "ctx.fileFallback": "File",
      "ctx.downloadOrig": "Download original",
      "ctx.unfav": "Remove from Favorites",
      "ctx.fav": "Add to Favorites",
      "ctx.addToAlbum": "Add to album…",
      "ctx.removeFromAlbum": "Remove from album",
      "ctx.downloadAlbum": "Download album",
      "ctx.albumInfo": "Album info",
      "ctx.deleteAlbum": "Delete album",
      "album.emptyDownload": "This album has no files yet",
      "album.infoFiles": "Files: {total} (photos: {photos}, videos: {videos})",
      "album.infoSize": "Total size: {size}",
      "album.infoLarge": "Files > 20 MB (open in Telegram): {count}",
      "album.infoPeriod": "Date range: {from} — {to}",
      "album.infoEmpty": "This album is empty.",
      "album.deleteConfirm": "Delete album “{name}”? Photos will stay in your library.",
      "album.deleted": "Album deleted",
      "ctx.addTag": "Add #tag…",
      "ctx.info": "Info",
      "ctx.keepHideCount": "Keep & hide ({count})",
      "ctx.keepHideOne": "Keep (hide from Similar)",
      "ctx.trashCount": "Move to Trash ({count})",
      "ctx.trashOne": "Move to Trash (24h)",

      // Upload modal
      "upload.titlePc": "Upload",
      "upload.titlePhone": "Upload from Phone",
      "upload.folderTitle": "Choose a folder on your computer",
      "upload.folderDesc": "Pick any folder with photos and videos — a progress bar with Pause and Stop will appear at the top of the gallery. <b>Your originals stay untouched.</b>",
      "upload.folderSafe": "Originals stay untouched (read-only)",
      "upload.pickBtn": "Choose folder…",
      "upload.pickingBtn": "Choosing folder…",
      "upload.pickOtherBtn": "Change folder",
      "upload.startBtn": "Start upload",
      "upload.folderNoneFound": "No supported photos or videos found",
      "upload.folderFound": "Found {count} photos & videos",
      "upload.folderFoundHeavy": "Found {count} photos & videos ({heavy} over 49 MB — stay in place, send via paste in Telegram)",
      "upload.folderSkipped": "Skipped {count} other file(s) ({exts})",
      "upload.folderSkippedPlain": "Skipped {count} other file(s)",
      "upload.preserveFolders": "Keep folders as albums & Telegram topics",
      "upload.folderAlbumsPreview": "Albums & topics ({count}): {list}",
      "upload.folderAlbumsMore": " and {n} more",
      "upload.folderAlreadyRunning": "An upload is already running — wait for it to finish.",
      "upload.folderStarted": "Started uploading from “{name}” (originals stay untouched)",
      "upload.folderPickErr": "Could not choose folder",
      "upload.folderStartErr": "Could not start folder upload",
      "upload.inboxTitle": "<code>inbox/</code> folder",
      "upload.inboxQueue": "In queue:",
      "upload.inboxHint": "After upload, files move to <code>uploaded/</code>, and &gt;49 MB to <code>heavy_files/</code>.",
      "upload.inboxStartBtn": "Upload all from inbox/",
      "upload.inboxOpenBtn": "Open inbox/",
      "upload.inboxOpenTitle": "Open the inbox/ folder on your computer",
      "upload.heavyTitle": "Large files (over 50 MB)",
      "upload.heavyDesc": "Originals stay untouched — zero extra disk space used. Start sorting, copy files with one click, and paste into <b>“{topic}”</b> without compression.",
      "upload.heavyHintMac": "In Telegram, open <b>“{topic}”</b> → press <b>⌘V</b> → <b>•••</b> → <b>Send without compression</b> → Send. You can copy the next batch right away without waiting.",
      "upload.heavyHintWin": "In Telegram, open <b>“{topic}”</b> → press <b>Ctrl+V</b> → uncheck compression (<b>as File</b>) → Send. You can copy the next batch right away without waiting.",
      "upload.heavyLastEvent": "Latest file: {name}",
      "upload.heavyPrepareBtn": "Prepare & start sorting",
      "upload.heavyPreparingBtn": "Preparing...",
      "upload.heavyRunningBtn": "Sorting...",
      "upload.heavyCopyAllBtn": "📋 Copy files ({count})",
      "upload.heavyCopyBatchBtn": "📋 Copy {start}–{end} of {total}",
      "upload.heavyCopyingBtn": "Copying...",
      "upload.heavyCopyAgainBtn": "📋 Copy remaining ({count})",
      "upload.heavyAllCopiedNote": "All files copied — Telegram is uploading them in the background.",
      "upload.heavyCopiedToastMac": "Copied {count} file(s). In Telegram open “{topic}” → ⌘V → ••• → Without compression.",
      "upload.heavyCopiedToastWin": "Copied {count} file(s). In Telegram open “{topic}” → Ctrl+V → send as File.",
      "upload.heavyWarnOffline": "{count} file(s) unavailable — reconnect your external drive",
      "upload.heavyWarnOver2gb": "{count} file(s) over 2 GB — requires Telegram Premium to upload",
      "upload.heavyWarnOver4gb": "{count} file(s) over 4 GB — Telegram does not accept files larger than 4 GB",
      "upload.heavyStopBtn": "Stop",
      "upload.heavyOpenBtn": "Open heavy_files/",
      "upload.heavyOpenTitle": "Open the heavy_files/ folder on your computer",
      "upload.heavyClearBtn": "Clear list",
      "upload.heavyClearTitle": "Remove external files from this list (originals stay untouched)",
      "upload.heavyClearedToast": "List cleared (originals on disk untouched)",
      "upload.heavyEmptyToast": "No large files (>49 MB) in the queue.",
      "upload.heavyReadyToast": "Ready ({count})! Click Copy and paste into “{topic}” without compression.",
      "upload.phoneDropTitle": "Select photos & videos from phone",
      "upload.phoneDropSub": "Uncompressed originals (HEIC, RAW, JPG, PNG, MOV, MP4). Keep your screen unlocked while uploading.",
      "upload.directUploading": "Uploading {idx} of {total}: {name}...",
      "upload.directDone": "Done: {parts}",
      "upload.directPartOk": "uploaded {n}",
      "upload.directPartSkip": "skipped/duplicates {n}",
      "upload.directPartHeavy": "large (>49 MB): {n}",
      "upload.directPartErr": "errors {n}",

      // Backup & Cache modal
      "backup.title": "Backup & Cache",
      "backup.footerTitle": "Open Backup & Cache",
      "backup.shortNone": "Backup: not created yet",
      "backup.shortAt": "Backup: {date}",
      "backup.modalNone": "Last backup: not created yet (runs automatically after upload)",
      "backup.modalAt": "Last backup: {date}",
      "backup.todayAt": "today at {time}",
      "backup.yesterdayAt": "yesterday at {time}",
      "backup.dateAt": "{date} at {time}",
      "backup.nowBtn": "Back up database to Telegram",
      "backup.savingBtn": "Saving...",
      "backup.doneBtn": "Done ({file})",
      "backup.restoreBtn": "Restore from backup",
      "backup.openTgBtn": "Open Backup in Telegram",
      "backup.restoringBtn": "Restoring...",
      "backup.clearCacheBtn": "Clear video cache",
      "backup.clearingCacheBtn": "Clearing...",
      "backup.cacheCleared": "Video cache cleared ({size} freed)",
      "backup.hint": "After uploading, a compact catalog backup (~1–5 MB, no photos or videos) is automatically saved to the <b>Backup</b> topic. To move your gallery to another computer, download the latest <code>.db.gz</code> file from <b>Backup</b> and select it above.",
      "backup.cacheSize": "Disk cache: thumbnails — {thumbs} • videos — {videos}",
      "ocr.title": "Apple Vision OCR (macOS)",
      "ocr.desc": "Recognizes text in screenshots and photos locally for search",
      "ocr.startBtn": "Recognize text (OCR)",
      "ocr.runningBtn": "Running OCR...",
      "ocr.stopBtn": "Stop",
      "upload.titleCloud": "Upload to cloud",
      "upload.dropTitleCloud": "Choose photos or videos",
      "upload.dropSubCloud": "Sends directly to Telegram (up to 49 MB)",
      "cloud.authSub": "Enter the phone number linked to your Telegram account. You will receive a sign-in confirmation request.",
      "cloud.country": "Country",
      "cloud.countryPh": "Select country",
      "cloud.phone": "Phone number",
      "cloud.codePh": "Code",
      "cloud.phonePh": "Phone number",
      "cloud.continueBtn": "Continue",
      "cloud.checking": "Checking...",
      "cloud.waitTitle": "Confirm sign-in in Telegram",
      "cloud.waitDesc": "The bot sent a request to Telegram. Tap <b>«Allow login»</b> ({time}).",
      "cloud.cancelBtn": "Cancel",
      "cloud.errDial": "Select a country or enter a country code.",
      "cloud.errPhone": "Enter your full phone number.",
      "cloud.errDenied": "Sign-in was denied in Telegram.",
      "cloud.errExpired": "Request timed out. Please try again.",
      "view.modeLabel": "Gallery view",
      "view.modeDays": "By Day",
      "view.modeGrid": "Grid",
      "backup.restoreConfirm": "Replace your current local gallery ({count} items) with backup “{file}”?\n\nA copy of your current database will be saved in data/old_databases/ just in case.",
      "backup.restoreTitle": "Restore from backup",
      "backup.restoreConfirmBtn": "Restore",
      "backup.restoringToast": "Restoring gallery from backup...",
      "backup.restoredWarn": "Restored {count} items. {warn}",
      "backup.restoredOk": "Gallery restored: {count} items! Thumbnails will load automatically as you scroll.",
      "backup.restoreErr": "Could not restore backup",

      // QR modal
      "qr.title": "Open on Phone",
      "cloud.syncCardTitle": "Connect Desktop App",
      "cloud.syncCardHint": "Paste the site URL and code below into your local desktop app to send your library and previews here.",
      "cloud.siteUrlLabel": "Site URL",
      "cloud.syncTokenLabel": "Connection Code",
      "cloud.copyBtn": "Copy",
      "cloud.copied": "Copied!",
      "cloud.regenTokenBtn": "New Code",
      "cloud.regenConfirm": "The previous code will stop working on your PC. Generate a new code?",
      "cloud.fixWebhookBtn": "Check Bot",
      "cloud.webhookOk": "✅ Login bot connected",
      "cloud.webhookErr": "⚠️ Could not connect bot",
      "qr.tabIp": "Wi-Fi IP",
      "qr.tabMdns": ".local address (Mac + iPhone)",
      "qr.selectIpAria": "Select Wi-Fi IP",
      "qr.hints": '<div><b>iPhone (Safari):</b> “Share → Add to Home Screen” opens as a full-screen app.</div><div style="margin-top:6px;"><b>Android (Chrome):</b> “Menu → Install app” or “Add to Home screen”.</div><div style="margin-top:6px;"><b>Security:</b> protected by your phone number and Telegram bot confirmation — strangers with the link see nothing.</div>',

      // Telegram fallback modal & Lightbox & Info sheet
      "tg.title": "Open in Telegram",
      "tg.openBtn": "Open message in Telegram",
      "tg.openShort": "Open in Telegram",
      "tg.missing": "Could not build a direct link automatically. Find this file manually in your Telegram group.",
      "tg.over20Desc": "{name}{size} is over 20 MB — Telegram does not let bots send files this large directly to the browser. Open the original in your Telegram group:",
      "tg.listHint": "Open each file in Telegram ({count}):",
      "tg.over20Toast": "This file is over 20 MB — open the original in your Telegram group.",
      "tg.thisFile": "This file",
      "lb.tgTitle": "Open original in Telegram (if video won't play in browser or file is over 20 MB)",
      "lb.favTitle": "Favorite",
      "lb.infoTitle": "Info",
      "lb.original": "Original",
      "lb.deleteTitle": "Move to Trash (24h)",
      "lb.closeTitle": "Close",
      "lb.over20Overlay": "File is over 20 MB — open the original in Telegram",
      "lb.videoCodecOverlay": "Your browser cannot play this video codec (e.g., iPhone HEVC on Windows) or the file is unavailable. Open the original in Telegram:",
      "lb.videoOver20Overlay": "Video ({size}) is over 20 MB — Telegram does not allow direct browser streaming. Open the original in Telegram:",
      "lb.previewHint": " • preview (use Original button above)",
      "lb.loadingOriginal": " • loading original…",
      "lb.originalLoaded": " • original",
      "lb.livePlayErr": "Could not play Live Photo in browser — open the original using the Telegram button.",
      "lb.liveVideoErr": "Browser could not play the Live Photo clip — try the Telegram button.",
      "lb.videoBadge": "Video",
      "info.date": "Date Taken",
      "info.size": "Size & Format",
      "info.camera": "Camera / Device",
      "info.cameraUnknown": "Unknown",
      "info.topic": "Telegram Folder",
      "info.mapBtn": "Open location on OpenStreetMap",
      "info.tgBtn": "Show message in Telegram",
      "info.galleryBtn": "Show in Library",
      "info.tagsLabel": "Hashtags",
      "info.tagsPlaceholder": "#vacation #family",
      "info.saveBtn": "Save",
      "info.savedBtn": "Saved",
      "info.saveTagsErr": "Could not save tags: {err}",

      // Stories / Memories
      "memories.title": "On This Day in Past Years",
      "story.pauseTitle": "Pause / Resume (Space)",
      "story.downloadTitle": "Download original",
      "story.prevTitle": "Previous",
      "story.nextTitle": "Next",
      "story.sub": "{date} • {idx} of {total}{years}",
      "story.yearCounter": " • {cur}/{all} yr",
      "story.videoPlayErr": "Browser could not play this video — open the original in Telegram:",
      "story.videoOver20": "Video ({size}) is over 20 MB. Open the original in Telegram:",

      // Empty states
      "empty.title": "Nothing here yet",
      "empty.mainDesc": "Upload new photos and videos or send your library here from the desktop app.",
      "empty.uploadBtn": "Upload photos",
      "empty.restoreBtn": "Restore gallery from backup",
      "empty.restoreHint": "Reinstalled the app and already have photos in your group? <b>Restore your backup first</b> — download the latest <code>tg_cloud_backup_*.db.gz</code> from the <b>Backup</b> topic in Telegram to avoid duplicates.",
      "empty.searchDesc": "No matches found. Try a different word, date, or #tag.",
      "empty.albumDesc": "No photos or videos in this album yet.",
      "empty.genericDesc": "No photos or videos here yet.",
      "date.none": "No date",

      // Trash screen
      "trash.loading": "Loading Recently Deleted...",
      "trash.heading": "Recently Deleted ({count})",
      "trash.restoreAllBtn": "Restore all",
      "trash.purgeAllBtn": "Empty Trash",
      "trash.info": "Items stay here for <b>24 hours</b> (or delete immediately with “Empty Trash”). While here, originals remain in Telegram so deleting and restoring are instant.",
      "trash.emptyTitle": "Recently Deleted is empty",
      "trash.emptyDesc": "Deleted photos and videos appear here for 24 hours before being permanently removed from Telegram.",
      "trash.soon": "deleting soon",
      "trash.hoursLeft": "~{h}h left",
      "trash.restoreOne": "Restore",
      "trash.restoreOneTitle": "Restore",
      "trash.purgeOne": "Delete",
      "trash.purgeOneTitle": "Delete permanently from Telegram",
      "trash.purgeTitle": "Delete permanently?",
      "trash.purgeConfirmBtn": "Delete permanently",
      "trash.purgeAllConfirm": "Permanently delete {files} from Telegram and the gallery? This cannot be undone.",
      "trash.purgeOneConfirm": "Permanently delete this file from Telegram? This cannot be undone.",
      "trash.purgedPartial": "Removed from gallery: {purged}. Telegram blocked deleting {failed} old messages — remove them manually in the group.",
      "trash.purgedOver48": "Cleared {files} (messages older than 48 hours were replaced with an empty placeholder in Telegram).",
      "trash.purgedOk": "Permanently deleted from Telegram: {files}",
      "trash.purgeErr": "Could not empty Trash: {err}",
      "trash.restoredAll": "All files restored to the gallery",
      "trash.restoredOne": "File restored to the gallery",
      "trash.restoreErr": "Could not restore: {err}",
      "trash.moveConfirmOne": "Move “{name}” to Recently Deleted for 24 hours?",
      "trash.moveConfirmMany": "Move {files} to Recently Deleted for 24 hours?",
      "trash.moveTitle": "Move to Recently Deleted",
      "trash.movedOne": "Moved to Recently Deleted for 24h",
      "trash.movedMany": "Moved to Recently Deleted for 24h ({files})",
      "trash.deleteErr": "Could not delete: {err}",

      // Similar / Duplicates screen
      "sim.searchingTitle": "Finding similar photos & duplicates…",
      "sim.searchingDesc": "Comparing photo previews",
      "sim.modeStrict": "Duplicates",
      "sim.modeStrictTitle": "Near-identical copies only",
      "sim.modeStrictDesc": "Near-identical copies and accidental duplicates",
      "sim.modeNormal": "Bursts",
      "sim.modeNormalTitle": "Multiple shots of the same scene",
      "sim.modeNormalDesc": "Burst shots — several photos taken right after each other",
      "sim.modeWide": "Similar",
      "sim.modeWideTitle": "Similar angles and scenes",
      "sim.modeWideDesc": "Similar scenes and angles taken within 30 minutes",
      "sim.inclScreenshots": " • including screenshots",
      "sim.modeAria": "Similarity sensitivity",
      "sim.summary": "Found {groups} groups • {copies}{more}",
      "sim.summaryMore": " + more",
      "sim.selectAllCopies": "Select all copies ({count})",
      "sim.emptyTitle": "No similar groups found",
      "sim.emptyDesc": "Try switching the mode to <b>Bursts</b> or <b>Similar</b> above.",
      "sim.batchDoneTitle": "Current batch reviewed",
      "sim.batchDoneMore": "There are more similar groups in your library — click below.",
      "sim.batchDoneEnd": "No more duplicates left in this mode.",
      "sim.nextBatchBtn": "Check next batch",
      "sim.groupTitle": "Group of {count} photos • {date}",
      "sim.keepAllBtn": "Keep all",
      "sim.keepAllTitle": "Keep all photos and hide this group",
      "sim.deleteCopiesBtn": "Delete {copies}",
      "sim.bestBadge": "BEST",

      // Albums, tags, downloads, dialogs
      "album.newPrompt": "Enter a name for the new album:",
      "album.newTitle": "New Album",
      "album.newPlaceholder": "e.g. Vacation 2025 or Documents",
      "album.createBtn": "Create",
      "album.createErr": "Could not create album: {err}",
      "album.emptyAddPrompt": "No albums yet. Enter a name for your first album:",
      "album.addTitle": "Add to Album",
      "album.addPlaceholder": "e.g. Vacation 2025",
      "album.createAddBtn": "Create & add",
      "album.pickPrompt": "Choose an album for {files} or type a new name:",
      "album.pickPlaceholder": "Or enter a new album name...",
      "album.addedToast": "Added to album “{name}”",
      "album.err": "Album error: {err}",
      "tag.promptOne": "Enter a hashtag for this photo:",
      "tag.promptMany": "Enter a hashtag for {files}:",
      "tag.title": "Add Hashtag",
      "tag.placeholder": "#vacation",
      "tag.err": "Could not save tag: {err}",
      "dl.iphoneToast": "On iPhone, originals save to Files → Downloads — tap Share → Save to Photos from there.",
      "dl.allOver20": "All selected files ({count}) are over 20 MB — open them directly in your Telegram group:",
      "dl.zipFailed": "Could not create ZIP archive",
      "dl.zipSkipped": "ZIP downloaded, but {count} file(s) over 20 MB were skipped — open them directly in Telegram:",
      "dl.zipErr": "ZIP error: {err}",
      "dl.zipPrepTitle": "Preparing ZIP archive: {done} of {total}",
      "dl.zipPrepMeta": "Downloaded {size}",
      "dl.zipPrepMetaSkip": "Downloaded {size} • skipped >20 MB: {skipped}",
      "dl.zipCancelBtn": "Cancel",
      "dl.zipCancelled": "ZIP preparation cancelled",
      "dl.zipStarted": "ZIP download started ({files})",
      "dl.zipCloudLimit": "Selection is too large for a single browser ZIP ({size}) — please select fewer files at once",
      "dl.downloading": "Downloading...",
      "dl.preparing": "Preparing ({count})...",
      "dl.partialOver20": "{count} selected file(s) are over 20 MB — download them directly in Telegram:",
      "dl.err": "Download error: {err}",
      "dialog.confirmTitle": "Confirm",
      "dialog.confirmBtn": "Confirm",
      "dialog.ok": "OK",
      "dialog.cancel": "Cancel",
      "dialog.promptTitle": "Enter value",
      "err.http": "Error {status}",
      "err.generic": "Error: {err}",
      "err.title": "Error",
      "err.action": "Action failed",
      "err.fav": "Favorite error: {err}",
      "err.sync": "Refresh error: {err}",
      "stats.summary": "{files} • {size}",

      // Plurals
      "pl.file_one": "{n} file",
      "pl.file_other": "{n} files",
      "pl.copy_one": "{n} copy",
      "pl.copy_other": "{n} copies",
      "pl.yearAgo_one": "{n} year ago",
      "pl.yearAgo_other": "{n} years ago",
    },
  };

  function safeReadStorage(key) {
    try {
      return global.localStorage ? global.localStorage.getItem(key) : null;
    } catch (_) {
      return null;
    }
  }

  function safeWriteStorage(key, val) {
    try {
      if (global.localStorage) global.localStorage.setItem(key, String(val));
    } catch (_) {}
  }

  function normalizeLang(raw) {
    const s = String(raw || "").trim().toLowerCase();
    if (s === "en" || s.startsWith("en-") || s.startsWith("en_")) return "en";
    if (s === "ru" || s.startsWith("ru-") || s.startsWith("ru_")) return "ru";
    return "";
  }

  function detectInitialLang() {
    const saved = normalizeLang(safeReadStorage("tg_lang"));
    if (saved) return saved;
    const nav = (global.navigator && (global.navigator.language || (global.navigator.languages && global.navigator.languages[0]))) || "";
    return nav.toLowerCase().startsWith("ru") ? "ru" : "en";
  }

  let currentLang = detectInitialLang();

  function getLang() {
    return currentLang;
  }

  function getLocale() {
    return currentLang === "en" ? "en-US" : "ru-RU";
  }

  function t(key, vars) {
    const table = DICT[currentLang] || DICT.ru;
    let str = table[key];
    if (str === undefined) str = DICT.ru[key];
    if (str === undefined) return key;
    if (vars && typeof vars === "object") {
      for (const [k, v] of Object.entries(vars)) {
        str = str.split(`{${k}}`).join(v === undefined || v === null ? "" : String(v));
      }
    }
    return str;
  }

  const _pluralRulesCache = {};
  function selectPluralCategory(lang, n) {
    try {
      if (typeof Intl !== "undefined" && typeof Intl.PluralRules === "function") {
        if (!_pluralRulesCache[lang]) {
          _pluralRulesCache[lang] = new Intl.PluralRules(lang);
        }
        return _pluralRulesCache[lang].select(n);
      }
    } catch (_) {}
    if (lang === "ru") {
      if (n % 10 === 1 && n % 100 !== 11) return "one";
      if ([2, 3, 4].includes(n % 10) && ![12, 13, 14].includes(n % 100)) return "few";
      return "many";
    }
    return n === 1 ? "one" : "other";
  }

  function tPlural(baseKey, count, extraVars) {
    const n = Math.abs(Number(count) || 0);
    const cat = selectPluralCategory(currentLang, n);
    const table = DICT[currentLang] || DICT.ru;
    const key =
      table[`${baseKey}_${cat}`] !== undefined
        ? `${baseKey}_${cat}`
        : table[`${baseKey}_many`] !== undefined
          ? `${baseKey}_many`
          : `${baseKey}_other`;
    return t(key, Object.assign({ n: Number(count) || 0 }, extraVars || {}));
  }

  function monthName(month1to12) {
    const idx = Number(month1to12) - 1;
    const arr = MONTHS[currentLang] || MONTHS.ru;
    return arr[idx] || "";
  }

  function formatTopicTitle(topic) {
    if (!topic) return "";
    if (topic.kind === "screenshots") return t("nav.screenshots");
    if (topic.kind === "month" && topic.year && topic.month) {
      const m = monthName(topic.month);
      if (m) return `${topic.year} — ${m}`;
    }
    return topic.title || "";
  }

  function syncLangButtons() {
    document.querySelectorAll("[data-lang-btn]").forEach((btn) => {
      const isAct = btn.dataset.langBtn === currentLang;
      btn.classList.toggle("active", isAct);
      btn.setAttribute("aria-pressed", isAct ? "true" : "false");
    });
  }

  function applyI18n(root) {
    const scope = root || document;
    if (document.documentElement) {
      document.documentElement.lang = currentLang;
    }
    scope.querySelectorAll("[data-i18n]").forEach((el) => {
      el.textContent = t(el.dataset.i18n);
    });
    scope.querySelectorAll("[data-i18n-html]").forEach((el) => {
      el.innerHTML = t(el.dataset.i18nHtml);
    });
    scope.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
      el.placeholder = t(el.dataset.i18nPlaceholder);
    });
    scope.querySelectorAll("[data-i18n-title]").forEach((el) => {
      el.title = t(el.dataset.i18nTitle);
    });
    scope.querySelectorAll("[data-i18n-aria]").forEach((el) => {
      el.setAttribute("aria-label", t(el.dataset.i18nAria));
    });
    syncLangButtons();
  }

  function setLang(lang, { persist = true } = {}) {
    const next = normalizeLang(lang) || "ru";
    currentLang = next;
    if (persist) safeWriteStorage("tg_lang", next);
    applyI18n(document);
    return currentLang;
  }

  global.I18N = {
    DICT,
    MONTHS,
    getLang,
    getLocale,
    setLang,
    t,
    tPlural,
    monthName,
    formatTopicTitle,
    applyI18n,
    syncLangButtons,
    normalizeLang,
    hasSavedLang: () => Boolean(normalizeLang(safeReadStorage("tg_lang"))),
  };
})(window);

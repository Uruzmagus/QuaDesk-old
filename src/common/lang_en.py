# -*- coding: utf-8 -*-
"""Английские тексты программы. Ключ - русский текст из tr(...); полноту проверяет tests/test_lang.py."""

TEXTS = {
    "Ошибка обработки %s: %s":
        "Error while handling %s: %s",
    "Этот ПК требует пароль":
        "This PC requires a password",
    "На этом ПК команды и обновления разрешены только через Tailscale. Включите в агенте галочку «Разрешить команды и обновления из локальной сети».":
        "On this PC, commands and updates are allowed only over Tailscale. Turn on “Allow commands and updates from the local network” in the agent.",
    "На этом ПК никто не вошёл в Windows: файлы и команды недоступны":
        "Nobody is signed in to Windows on this PC: files and commands are unavailable",
    "На этом ПК никто не вошёл в Windows":
        "Nobody is signed in to Windows on this PC",
    "Ошибка трансляции: %s":
        "Streaming error: %s",
    "На этом ПК передача звука не поддерживается":
        "This PC does not support sound streaming",
    "Просмотр экрана: %s (%s)":
        "Screen is being viewed: %s (%s)",
    "Ctrl+Alt+Del работает, когда агент установлен как служба":
        "Ctrl+Alt+Del works when the agent is installed as a service",
    "Новая папка":
        "New folder",
    "Ошибка создания папки: %s":
        "Could not create the folder: %s",
    "Удалено: %s":
        "Deleted: %s",
    "Ошибка удаления: %s":
        "Could not delete: %s",
    "Не удалось открыть: %s":
        "Could not open: %s",
    "Ошибка чтения папки: {0}":
        "Could not read the folder: {0}",
    "Захвачен файл с экрана ({0}, {1}): {2}":
        "Picked up a file from the screen ({0}, {1}): {2}",
    "Ошибка создания файла %s: %s":
        "Could not create the file %s: %s",
    "Файл %s не сохранён: %s":
        "The file %s was not saved: %s",
    "Получено: %s":
        "Received: %s",
    "Файл не найден: {0}":
        "File not found: {0}",
    "Отправка '{0}' ({1} КБ)...":
        "Sending “{0}” ({1} KB)...",
    "Отправка '{0}' завершена":
        "“{0}” has been sent",
    "Ошибка отправки файла: {0}":
        "Could not send the file: {0}",
    "Поиск QuaDesk-клиентов в локальной сети моста ({0})...":
        "Looking for QuaDesk agents in the bridge’s local network ({0})...",
    "Мост обнаружил клиентов в локальной сети: {0}":
        "Agents found by the bridge in its local network: {0}",
    "Не указан target_ip для подключения через мост.":
        "No target_ip given for the bridge connection.",
    "Мост ({0}) не смог подключиться к {1}:{2}: {3}":
        "The bridge ({0}) could not connect to {1}:{2}: {3}",
    "Мост открыт: {0} -> {1}:{2}":
        "Bridge opened: {0} -> {1}:{2}",
    "Мост закрыт: {0} -> {1}:{2}":
        "Bridge closed: {0} -> {1}:{2}",
    "Не удалось сохранить настройку: нет прав на запись":
        "Could not save the setting: no write permission",
    "Не удалось открыть порт %d: %s":
        "Could not open port %d: %s",
    "Агент %s запущен: %s:%d (%s)":
        "Agent %s started: %s:%d (%s)",
    "Пульт для телефона: http://%s:%d":
        "Phone remote: http://%s:%d",
    "Просмотр завершён: %s":
        "Viewing ended: %s",
    "Звук недоступен: %s":
        "Sound is unavailable: %s",
    "повёрнутый экран":
        "rotated screen",
    "монитор не найден в DXGI":
        "monitor not found in DXGI",
    "DXGI недоступен":
        "DXGI is unavailable",
    "Захват экрана через GDI (%s)":
        "Capturing the screen through GDI (%s)",
    "QuaDesk — Клиентский агент":
        "QuaDesk — Agent",
    "Компьютер: {0}   •   Tailscale IP: {1}":
        "Computer: {0}   •   Tailscale IP: {1}",
    "● Ожидание подключений":
        "● Waiting for connections",
    "Разрешить удаленное управление мышью и клавиатурой":
        "Allow remote control of mouse and keyboard",
    "Запускать агент автоматически при входе в Windows (в системном трее)":
        "Start the agent when I sign in to Windows (in the system tray)",
    "Пульт с телефона через браузер (только в сети Tailscale)":
        "Control from a phone browser (Tailscale network only)",
    "Разрешить команды и обновления из локальной сети":
        "Allow commands and updates from the local network",
    "Пароль…":
        "Password…",
    "Папка приема по умолчанию:":
        "Default folder for received files:",
    "Изменить...":
        "Change...",
    "Открыть":
        "Open",
    "Журнал подключений и передачи файлов:":
        "Connection and file transfer log:",
    "Скопировать Tailscale IP":
        "Copy Tailscale IP",
    "Свернуть в трей":
        "Hide to tray",
    "Остановить и выйти":
        "Stop and exit",
    "Открыть окно агента":
        "Open agent window",
    "Открыть папку входящих файлов":
        "Open received files folder",
    "Полный выход":
        "Exit completely",
    "разрешено":
        "allowed",
    "заблокировано (только просмотр)":
        "blocked (view only)",
    "Удаленное управление мышью и клавиатурой: {0}":
        "Remote control of mouse and keyboard: {0}",
    "Выберите папку для входящих файлов":
        "Choose a folder for received files",
    "Папка приема по умолчанию изменена на: {0}":
        "The folder for received files is now: {0}",
    "IP-адрес {0} скопирован в буфер обмена":
        "IP address {0} copied to the clipboard",
    "служба":
        "service",
    "без службы":
        "no service",
    "● Активно подключений: {0}":
        "● Active connections: {0}",
    "QuaDesk Client продолжает работу":
        "QuaDesk is still running",
    "Агент свернут в системный трей и готов к подключению по Tailscale.":
        "The agent is in the system tray and ready for connections over Tailscale.",
    "Служба QuaDesk продолжает работать: чтобы остановить её, нужны права администратора.":
        "The QuaDesk service keeps running: administrator rights are needed to stop it.",
    "QuaDesk: пароль":
        "QuaDesk: password",
    "Этот пароль спросит QuaDesk при подключении к этому компьютеру.":
        "QuaDesk will ask for this password when someone connects to this computer.",
    "Новый пароль, не короче %d символов":
        "New password, at least %d characters",
    "Ещё раз":
        "Repeat",
    "Без пароля: пускать всех, кто видит этот ПК в сети":
        "No password: let in anyone who can reach this PC over the network",
    "Сохранить":
        "Save",
    "Пароль слишком короткий":
        "The password is too short",
    "Пароли не совпадают":
        "The passwords do not match",
    "Не удалось сохранить: %s":
        "Could not save: %s",
    "QuaDesk — Клиентский агент (Win7)":
        "QuaDesk — Agent (Win7)",
    "Компьютер: {0}   •   IP: {1}:{2}":
        "Computer: {0}   •   IP: {1}:{2}",
    "Автоматически помещать принятые файлы в буфер обмена (Ctrl+V)":
        "Put received files on the clipboard automatically (Ctrl+V)",
    "Запускать агент автоматически при входе в Windows":
        "Start the agent when I sign in to Windows",
    "Папка приема:":
        "Received files:",
    "Скопировать IP":
        "Copy IP",
    "Выход":
        "Exit",
    "Остановить агент QuaDesk и выйти?":
        "Stop the QuaDesk agent and exit?",
    "Вход: по паролю":
        "Access: with a password",
    "Вход: без пароля":
        "Access: no password",
    "Пароль не задан, подключиться нельзя":
        "No password set, connections are refused",
    "Агент не отвечает":
        "The agent does not respond",
    "Передача не удалась: %s":
        "Transfer failed: %s",
    "Ошибка операции %s: %s":
        "Operation %s failed: %s",
    "Отправлено: %s":
        "Sent: %s",
    "по этому адресу отвечает другой компьютер":
        "a different computer answers at this address",
    "Отправлено напрямую на %s: %s":
        "Sent directly to %s: %s",
    "Команда из Центра: %s":
        "Command from the Control Center: %s",
    "Агент запущен из исходников, обновлять нечего":
        "The agent runs from source code, there is nothing to update",
    "Пакет обновления не получен":
        "The update package was not received",
    "Пакет для %s, а здесь %s":
        "The package is for %s, but this PC has %s",
    "В пакете нет %s":
        "The package does not contain %s",
    "Обновление до версии %s, агент перезапускается":
        "Updating to version %s, the agent will restart",
    "Это не пакет обновления QuaDesk":
        "This is not a QuaDesk update package",
    "Неверный MAC-адрес":
        "Invalid MAC address",
    "QuaDesk: агент не запустился: %s":
        "QuaDesk: the agent did not start: %s",
    "Удалённый доступ QuaDesk, включая экран входа в Windows":
        "QuaDesk remote access, including the Windows sign-in screen",
    "H.264 недоступен":
        "H.264 is unavailable",
    "Неверный пароль: %s":
        "Wrong password: %s",
    "Нужен пароль для %s":
        "Password required for %s",
    "Неверный пароль для %s":
        "Wrong password for %s",
    "%s временно закрыл вход: слишком много неверных паролей. Повторите через 10 минут":
        "%s has temporarily closed access: too many wrong passwords. Try again in 10 minutes",
    "На %s ещё не задан пароль: откройте там окно агента и нажмите «Пароль»":
        "No password is set on %s yet: open the agent window there and click “Password”",
    "%s не подтвердил, что знает пароль. Возможно, это другой компьютер":
        "%s could not prove it knows the password. It may be a different computer",
    "Рабочий стол":
        "Desktop",
    "Загрузки":
        "Downloads",
    "Документы":
        "Documents",
    "Домашняя":
        "Home",
    "Диск {0}:":
        "Drive {0}:",
    "Не удалось отправить запрос сканирования мосту.":
        "Could not send the scan request to the bridge.",
    "Мост разорвал соединение. Убедитесь, что на мосте установлена новая версия QuaDesk Client.":
        "The bridge closed the connection. Make sure the bridge has the new version of the QuaDesk agent.",
    "Ошибка сканирования на стороне моста.":
        "Scan failed on the bridge.",
    "Истекло время ожидания ответа от моста. Если на ПК-мосте старая версия QuaDesk Client, обновите её.":
        "The bridge did not reply in time. If the bridge PC has an old QuaDesk agent, update it.",
    "Не удалось связаться с мостом {0}: {1}":
        "Could not reach the bridge {0}: {1}",
    "Файл Tailscale скачался не полностью":
        "The Tailscale file was not downloaded completely",
    "Скачиваю Tailscale…":
        "Downloading Tailscale…",
    "Скачиваю Tailscale: %d из %d МБ":
        "Downloading Tailscale: %d of %d MB",
    "Не удалось скачать Tailscale: %s":
        "Could not download Tailscale: %s",
    "Проверяю подпись файла…":
        "Checking the file signature…",
    "Подпись Tailscale Inc. не подтвердилась, файл не запущен":
        "The Tailscale Inc. signature could not be confirmed, so the file was not run",
    "Устанавливаю Tailscale…":
        "Installing Tailscale…",
    "Windows не получила разрешение на установку Tailscale":
        "Windows did not get permission to install Tailscale",
    "Установка Tailscale не удалась (код %d)":
        "Tailscale installation failed (code %d)",
    "Вход не завершён. ":
        "Sign-in is not finished. ",
    "Tailscale не принял настройку":
        "Tailscale did not accept the setting",
    "Установить Tailscale":
        "Install Tailscale",
    "Установить":
        "Install",
    "Бесплатная программа, которая связывает ваши компьютеры в одну закрытую сеть.":
        "A free program that joins your computers into one private network.",
    "Войти в аккаунт Tailscale":
        "Sign in to Tailscale",
    "Войти":
        "Sign in",
    "Подключён, адрес этого ПК: %s":
        "Connected, address of this PC: %s",
    "Откроется браузер. Войдите через Google, Microsoft или GitHub. На всех компьютерах и телефоне нужен один и тот же аккаунт.":
        "Your browser will open. Sign in with Google, Microsoft or GitHub. Use the same account on all computers and on your phone.",
    "Связь до входа в Windows":
        "Connection before Windows sign-in",
    "Включить":
        "Turn on",
    "Без этого после перезагрузки ПК недоступен, пока кто-нибудь не войдёт в Windows.":
        "Without this, after a restart the PC is unreachable until someone signs in to Windows.",
    "Вход действует до %s, потом ПК пропадёт из сети. ":
        "The sign-in is valid until %s, then the PC will drop off the network. ",
    "Отключить срок действия входа":
        "Turn off sign-in expiry",
    "Бессрочный вход включён.":
        "The sign-in never expires.",
    "На сайте у этого ПК нажмите «⋯» справа → Disable key expiry.":
        "On the website, click “⋯” to the right of this PC → Disable key expiry.",
    "Дальше: на главном компьютере поставьте QuaDesk-Control-Setup.exe и войдите в тот же аккаунт Tailscale. Этот ПК сам появится в списке слева.":
        "Next: install QuaDesk-Control-Setup.exe on your main computer and sign in to the same Tailscale account. This PC will appear in the list on the left by itself.",
    "Дальше: на каждый ПК, которым хотите управлять, поставьте QuaDesk-Client-Setup.exe и войдите в тот же аккаунт Tailscale. ПК сами появятся в списке слева.":
        "Next: on every PC you want to control, install QuaDesk-Client-Setup.exe and sign in to the same Tailscale account. The PCs will appear in the list on the left by themselves.",
    "Завершите вход в браузере, окно обновится само…":
        "Finish signing in in the browser, this window will update by itself…",
    "Передача отменена":
        "Transfer canceled",
    "Связь прервана при отправке":
        "Connection lost while sending",
    "Связь прервана":
        "Connection lost",
    "Передача отменена отправителем":
        "Transfer canceled by the sender",
    "Ошибка на другой стороне":
        "Error on the other side",
    "Неожиданный ответ: %s":
        "Unexpected reply: %s",
    "Недопустимое имя файла: %r":
        "Invalid file name: %r",
    "Нет доступа к папке: %s":
        "No access to the folder: %s",
    "Файл не найден: %s":
        "File not found: %s",
    "Не удалось прочитать %s: %s":
        "Could not read %s: %s",
    "Контрольная сумма не совпала дважды: %s":
        "The checksum did not match twice: %s",
    "Файл изменился во время передачи: %s":
        "The file changed during the transfer: %s",
    "Не удалось записать файл: %s":
        "Could not write the file: %s",
    "Недопустимый ключ передачи":
        "Invalid transfer key",
    "Папка назначения не существует: %s":
        "The destination folder does not exist: %s",
    "Этот файл уже передаётся в ту же папку":
        "This file is already being transferred to the same folder",
    "Не хватает места на диске: нужно %d МБ, свободно %d МБ":
        "Not enough disk space: %d MB needed, %d MB free",
    "Неверная структура передачи":
        "Invalid transfer structure",
    "Получены не все файлы":
        "Not all files were received",
    "Получено больше данных, чем заявлено":
        "More data received than announced",
    "Нет связи с %s: %s":
        "No connection to %s: %s",
    "Максимум":
        "Maximum",
    "Обычное":
        "Normal",
    "Эконом":
        "Low",
    "Компьютеры":
        "Computers",
    "Обновить список":
        "Refresh list",
    "Меню":
        "Menu",
    "IP-адрес и Enter":
        "IP address and Enter",
    "IP компьютера, а через ПК-мост: локальный_IP@IP_моста":
        "Computer IP, or through a bridge PC: local_IP@bridge_IP",
    "Дважды щёлкните компьютер в списке слева\n\nF3 — удалённый экран на весь монитор":
        "Double-click a computer in the list on the left\n\nF3 — remote screen on the whole monitor",
    "Отменить передачи":
        "Cancel transfers",
    "Подключить все (до 4)":
        "Connect all (up to 4)",
    "Качество":
        "Quality",
    "Раскладка":
        "Layout",
    "Сетка":
        "Grid",
    "Один крупный":
        "One large",
    "Отправить файл на все ПК…":
        "Send a file to all PCs…",
    "Команда на все ПК…":
        "Run a command on all PCs…",
    "Мышь и клавиатура на все ПК":
        "Mouse and keyboard to all PCs",
    "Обновить агентов…":
        "Update agents…",
    "Ввод идёт на все открытые ПК":
        "Input goes to all open PCs",
    "Ввод идёт на один ПК":
        "Input goes to one PC",
    "Ищу компьютеры…":
        "Looking for computers…",
    "готов":
        "ready",
    "нет агента":
        "no agent",
    "выключен":
        "off",
    "  (этот ПК)":
        "  (this PC)",
    " через {0}":
        " via {0}",
    "Готовы к подключению: {0} из {1}":
        "Ready to connect: {0} of {1}",
    "Включаю {0}…":
        "Turning on {0}…",
    "Сигнал включения для {0} отправлен с {1} ПК. Обычно загрузка занимает около минуты.":
        "Wake-up signal for {0} was sent from {1} PCs. Starting up usually takes about a minute.",
    "Сигнал включения отправить не удалось":
        "Could not send the wake-up signal",
    "Подключить":
        "Connect",
    "Включить по сети":
        "Wake on LAN",
    "Найти ПК в его локальной сети":
        "Find PCs in its local network",
    "Подключить IP через этот ПК…":
        "Connect to an IP through this PC…",
    "Удалить из списка":
        "Remove from list",
    "Подключение через мост {0}":
        "Connection through bridge {0}",
    "Введите локальный IP компьютера в сети за {0} ({1}):":
        "Enter the local IP of a computer in the network behind {0} ({1}):",
    "Нет активных агентов":
        "No active agents",
    "Ни на одном компьютере в сети Tailscale пока не обнаружен запущенный QuaDesk Client.\n\nУстановите и запустите QuaDesk-Client-Setup.exe на управляемых компьютерах, затем нажмите «Обновить».":
        "No running QuaDesk agent has been found on any computer in the Tailscale network yet.\n\nInstall and run QuaDesk-Client-Setup.exe on the computers you want to control, then click “Refresh”.",
    "Сканирование локальной сети за мостом {0} ({1})...":
        "Scanning the local network behind bridge {0} ({1})...",
    "Не удалось просканировать сеть за мостом":
        "Could not scan the network behind the bridge",
    "Мост: {0} ({1})\n\n{2}":
        "Bridge: {0} ({1})\n\n{2}",
    "не определены":
        "not detected",
    "За мостом {0} агентов QuaDesk не найдено.":
        "No QuaDesk agents found behind bridge {0}.",
    "Клиенты не найдены":
        "No agents found",
    "В локальной сети за {0} ({1}) (подсети: {2}) не обнаружено запущенных QuaDesk Client на порту {3}.\n\nУбедитесь, что на нужных ПК установлен и запущен QuaDesk Client, или добавьте адрес вручную через ПКМ → «Подключить IP через этот мост...».":
        "No running QuaDesk agents on port {3} were found in the local network behind {0} ({1}) (subnets: {2}).\n\nMake sure the QuaDesk agent is installed and running on those PCs, or add an address by hand: right-click → “Connect to an IP through this PC…”.",
    "Найдены ПК за мостом {0}":
        "PCs found behind bridge {0}",
    "Обнаружены компьютеры с QuaDesk Client и сохранены в список:\n\n":
        "Computers with the QuaDesk agent were found and saved to the list:\n\n",
    "\n\nПодключить найденные рабочие столы прямо сейчас?":
        "\n\nConnect to their desktops now?",
    "Проверка подключения к {0} через мост {1} ({2})...":
        "Checking the connection to {0} through bridge {1} ({2})...",
    "⚠ Агент {0} не ответил через мост {1} ({2})":
        "⚠ Agent {0} did not respond through bridge {1} ({2})",
    "Агент не отвечает через мост":
        "The agent does not respond through the bridge",
    "Не удалось подключиться к {0}:{1} через мост {2} ({3}).\n\nПроверьте, что:\n• на целевом ПК {4} запущен QuaDesk Client;\n• на ПК-мосте ({5}) установлена обновлённая версия QuaDesk Client.":
        "Could not connect to {0}:{1} through bridge {2} ({3}).\n\nCheck that:\n• the QuaDesk agent is running on the target PC {4};\n• the bridge PC ({5}) has an up-to-date QuaDesk agent.",
    "Проверка подключения к {0}...":
        "Checking the connection to {0}...",
    "Не удалось связаться с QuaDesk Client по адресу {0}:{1}.\nУбедитесь, что на том ПК запущен QuaDesk Client, открыт порт 49880 и компьютеры находятся в сети Tailscale или в одной локальной сети.":
        "Could not reach the QuaDesk agent at {0}:{1}.\nMake sure the QuaDesk agent is running on that PC, port 49880 is open, and the computers are in the same Tailscale or local network.",
    "Компьютер {0} ({1}) уже открыт на экране.":
        "Computer {0} ({1}) is already open.",
    "Максимум 4 компьютера":
        "4 computers at most",
    "На экране уже открыто {0} рабочих стола.\nЗакройте одну из плиток (кнопка ✕), чтобы добавить другой компьютер.":
        "{0} desktops are already open.\nClose one of them (the ✕ button) to add another computer.",
    "Подключён {0}":
        "Connected: {0}",
    " через мост {0}":
        " through bridge {0}",
    "Подключаюсь: {0}{1}":
        "Connecting: {0}{1}",
    "Исходный узел {0} не подключен":
        "The source PC {0} is not connected",
    "Текст скопирован с {0}":
        "Text copied from {0}",
    "📋 Скопировано с {0}: {1} — можно нажать Ctrl+V на этом ПК!":
        "📋 Copied from {0}: {1} — press Ctrl+V on this PC!",
    "Нет подключенных ПК":
        "No connected PCs",
    "Сначала подключите хотя бы один компьютер в сетку.":
        "Connect to at least one computer first.",
    "Выберите файлы для рассылки на все подключенные ПК":
        "Choose files to send to all connected PCs",
    "Запущена рассылка {0} файл(ов) на {1} ПК":
        "Sending {0} file(s) to {1} PCs",
    "Готово: {0}":
        "Done: {0}",
    "Б":
        "B",
    "КБ":
        "KB",
    "МБ":
        "MB",
    "ГБ":
        "GB",
    "{0:.1f} ГБ":
        "{0:.1f} GB",
    "Подключение…":
        "Connecting…",
    "🧲 Кликните по файлу/папке на экране этого ПК, чтобы перетащить на другой ПК":
        "🧲 Click a file or folder on this PC’s screen to drag it to another PC",
    "📥 Отпустите здесь → папка под курсором ({0}, {1}) или Рабочий стол":
        "📥 Drop here → folder under the cursor ({0}, {1}) or Desktop",
    "Имя файла / папки":
        "File / folder name",
    "Размер":
        "Size",
    "Тип":
        "Type",
    ".. (Наверх)":
        ".. (Up)",
    "{0} объектов":
        "{0} items",
    "Из {0}":
        "From {0}",
    "Меню этого ПК":
        "Menu for this PC",
    "На весь экран (F3)":
        "Full screen (F3)",
    "Отключиться":
        "Disconnect",
    "На уровень выше":
        "Up one level",
    "Быстрый переход к папкам этого ПК":
        "Jump to a folder on this PC",
    "Путь к папке на удаленном ПК...":
        "Folder path on the remote PC...",
    "Обновить список файлов":
        "Refresh file list",
    "Отправить…":
        "Send…",
    "Отправить файл со своего ПК в открытую папку":
        "Send a file from your PC to the open folder",
    "+ Папка":
        "+ Folder",
    "Создать новую папку в текущей директории на удалённом ПК":
        "Create a new folder in the current directory on the remote PC",
    "Файлы":
        "Files",
    "Звук":
        "Sound",
    "Только просмотр":
        "View only",
    "Отправить клавиши":
        "Send keys",
    "Диспетчер задач":
        "Task Manager",
    "Отпустить залипшие клавиши":
        "Release stuck keys",
    "Взять файл с экрана (Alt+клик)":
        "Pick up a file from the screen (Alt+click)",
    "{0}\nВерсия агента: {1}":
        "{0}\nAgent version: {1}",
    "ЦП {0:.0f}%  ОЗУ {1:.0f}%  C: {2:.0f} ГБ":
        "CPU {0:.0f}%  RAM {1:.0f}%  C: {2:.0f} GB",
    "{0} к/с, задержка {1} мс, {2}×{3}":
        "{0} fps, delay {1} ms, {2}×{3}",
    "Экран {0}":
        "Screen {0}",
    "{0}   •   F3 — выйти из полного экрана":
        "{0}   •   F3 — exit full screen",
    "Клавиши отпущены на {0}":
        "Keys released on {0}",
    "Папка":
        "Folder",
    "Файл":
        "File",
    "Открыт файл на {0}: {1}":
        "File opened on {0}: {1}",
    "Открыть на этом ПК":
        "Open on that PC",
    "Копировать":
        "Copy",
    "Скачать на мой Рабочий стол":
        "Download to my Desktop",
    "Удалить":
        "Delete",
    "Скопировано из {0}: {1}. Нажмите Ctrl+V или 'Вставить сюда' на любом ПК!":
        "Copied from {0}: {1}. Press Ctrl+V or “Paste here” on any PC!",
    "Удалить?":
        "Delete?",
    "Удалить безвозвратно с {0}?\n\n{1}":
        "Delete permanently from {0}?\n\n{1}",
    "Отправить файлы на {0}":
        "Send files to {0}",
    "Имя новой папки:":
        "Name of the new folder:",
    "На экране {0} в этой точке не найдено выделенного файла. Выделите иконку на Рабочем столе или в Проводнике.":
        "No selected file was found at this point on the screen of {0}. Select an icon on the Desktop or in Explorer.",
    "С экрана {0} → перетащите на другой ПК":
        "From the screen of {0} → drag to another PC",
    "Захвачен файл с экрана {0}: {1} — перетащите на любой другой рабочий стол!":
        "File picked up from the screen of {0}: {1} — drag it to any other desktop!",
    "Буфер захвачен с {0}: {1}":
        "Clipboard taken from {0}: {1}",
    "Текст скопирован с {0} ({1} симв.)":
        "Text copied from {0} ({1} characters)",
    "📋 Вставка с этого ПК на {0}: {1}...":
        "📋 Pasting from this PC to {0}: {1}...",
    "📝 Текст с этого ПК вставлен на {0}":
        "📝 Text from this PC pasted on {0}",
    "📝 Текст вставлен на {0}":
        "📝 Text pasted on {0}",
    "Команда на все ПК":
        "Command on all PCs",
    "Например: ipconfig /all":
        "For example: ipconfig /all",
    "Выполнить":
        "Run",
    "Остановить":
        "Stop",
    "связь прервана":
        "connection lost",
    "остановлена через 10 минут":
        "stopped after 10 minutes",
    "остановлена":
        "stopped",
    "код {0}":
        "code {0}",
    "ошибка":
        "error",
    "Обновление агентов до {0}":
        "Update agents to {0}",
    "Во время обновления связь с ПК прервётся примерно на полминуты.":
        "During the update the connection to a PC is lost for about half a minute.",
    "Пакеты обновления не найдены рядом с программой (папка agents).":
        "No update packages were found next to the program (agents folder).",
    "Обновить отмеченные":
        "Update selected",
    "{0} — проверяю…":
        "{0} — checking…",
    "не отвечает":
        "no response",
    "другая программа: один раз поставьте установщик вручную":
        "a different program: run the installer by hand once",
    "{0}, нет пакета для этой Windows":
        "{0}, no package for this Windows",
    ", уже новая":
        ", already up to date",
    "отправка {0}%":
        "sending {0}%",
    "не удалось: {0}":
        "failed: {0}",
    "перезапускается…":
        "restarting…",
    "обновлён до {0}":
        "updated to {0}",
    "новая версия не ответила за 2 минуты, проверьте этот ПК":
        "the new version did not respond within 2 minutes, check this PC",
    "Пароль":
        "Password",
    "Неверный пароль для «{0}». Попробуйте ещё раз:":
        "Wrong password for “{0}”. Try again:",
    "Введите пароль для «{0}»:":
        "Enter the password for “{0}”:",
    "Запомнить на этом ПК":
        "Remember on this PC",
    "Подставлять и для остальных моих ПК":
        "Use for my other PCs as well",
    "Включайте, если на всех ваших компьютерах задан один пароль":
        "Turn this on if all your computers have the same password",
    "Отмена":
        "Cancel",
    "Связь потеряна, переподключаюсь…":
        "Connection lost, reconnecting…",
    "Локальный файл не найден: {0}":
        "Local file not found: {0}",
    "Ошибка отправки {0}: {1}":
        "Could not send {0}: {1}",
    "{0}: {1} → Этот ПК":
        "{0}: {1} → This PC",
    "Скачано с {0}: {1} → {2}":
        "Downloaded from {0}: {1} → {2}",
    "{0}: {1} → этот ПК":
        "{0}: {1} → this PC",
    "Отменено: {0}":
        "Canceled: {0}",
    "Связь с {0} прервана":
        "Connection to {0} was lost",
    "  и ещё {0}":
        "  and {0} more",
    "  — нет связи, продолжу":
        "  — no connection, will continue",
    "  {0:.1f} МБ/с":
        "  {0:.1f} MB/s",
    "QuaDesk: подключение к сети":
        "QuaDesk: network connection",
    "Осталось подключить этот ПК к сети":
        "One thing left: connect this PC to the network",
    "Готово":
        "Done",
    "Настрою позже":
        "I will do it later",
    ". Можно <a style=\"color:#58A6FF\" href=\"%s\">скачать вручную</a>.":
        ". You can <a style=\"color:#58A6FF\" href=\"%s\">download it by hand</a>.",
    "Скачать вручную":
        "Download by hand",
    "Центр одновременного управления компьютерами в сети Tailscale":
        "Control many computers at once over your Tailscale network",
    "Установка — {0} v{1}":
        "Setup — {0} v{1}",
    "Мастер установки {0}":
        "{0} Setup",
    "{0}\nВерсия: {1} (Windows x64)":
        "{0}\nVersion: {1} (Windows x64)",
    "Папка установки:":
        "Installation folder:",
    "Обзор...":
        "Browse...",
    "Создать ярлык на Рабочем столе":
        "Create a Desktop shortcut",
    "Создать ярлык в меню «Пуск»":
        "Create a Start menu shortcut",
    "Работать как служба: доступ сразу после включения ПК, экран входа и UAC":
        "Run as a service: access right after power-on, sign-in screen and UAC",
    "Запускать Центр Управления автоматически при входе в Windows":
        "Start the Control Center when I sign in to Windows",
    "Запустить {0} сразу после установки":
        "Start {0} right after installation",
    "Установить Tailscale: без него ПК не увидят друг друга (на этом ПК не найден)":
        "Install Tailscale: without it the PCs cannot see each other (not found on this PC)",
    "Нажмите «Установить», чтобы начать установку.":
        "Click “Install” to begin.",
    "🚀 Установить":
        "🚀 Install",
    "Пароль для подключения к этому ПК:":
        "Password for connecting to this PC:",
    "Оставьте пустым, чтобы не менять":
        "Leave empty to keep the current one",
    "Не короче %d символов":
        "At least %d characters",
    "Для тихой установки нужен параметр --password=... или --no-password":
        "Silent installation needs --password=... or --no-password",
    "Придумайте пароль не короче %d символов":
        "Choose a password of at least %d characters",
    "Выберите папку для установки":
        "Choose the installation folder",
    "Создание директории установки...":
        "Creating the installation folder...",
    "Архив программы payload.zip не найден внутри установщика.":
        "The program archive payload.zip was not found inside the installer.",
    "Распаковка файлов {0}...":
        "Unpacking {0}...",
    "Создание ярлыков Windows...":
        "Creating Windows shortcuts...",
    "Настройка параметров автозапуска и деинсталлятора...":
        "Setting up autostart and the uninstaller...",
    "Настройка службы и брандмауэра...":
        "Setting up the service and firewall...",
    "Не удалось установить службу QuaDesk (код %d)":
        "Could not install the QuaDesk service (code %d)",
    "Проверка Tailscale...":
        "Checking Tailscale...",
    "Установка успешно завершена!":
        "Installation finished!",
    "{0} успешно установлен в:\n{1}":
        "{0} has been installed to:\n{1}",
    "Ошибка при установке: {0}":
        "Installation error: {0}",
    "Ошибка установки":
        "Installation error",
    "Установка завершена":
        "Installation finished",
    "Агент для компьютеров, которыми управляют":
        "Agent for the computers you control",
    "{0}\nВерсия: {1} (Windows 7 / 8 / 10 / 11)":
        "{0}\nVersion: {1} (Windows 7 / 8 / 10 / 11)",
    "Установить Tailscale: без него ПК не увидят друг друга (не найден)":
        "Install Tailscale: without it the PCs cannot see each other (not found)",
    "пустой - не менять":
        "empty - keep current",
    "не короче %d символов":
        "at least %d characters",
    "Пароль для подключения к этому ПК (%s) и ещё раз:":
        "Password for connecting to this PC (%s), twice:",
    "Настройка параметров автозапуска и брандмауэра...":
        "Setting up autostart and firewall...",
    "нет подсетей":
        "no subnets",
    "неизвестная ошибка":
        "unknown error",
}

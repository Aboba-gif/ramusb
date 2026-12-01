# RAM USB

[![Void Linux · x86_64](docs/badges/void.svg)](https://voidlinux.org/)
[![Sway · Wayland](docs/badges/sway.svg)](https://swaywm.org/)
[![Firefox · 3 profiles](docs/badges/firefox.svg)](https://www.firefox.com/)
[![Tor · bridges](docs/badges/tor.svg)](https://bridges.torproject.org/)
[![I2P · HTTP proxy](docs/badges/i2p.svg)](https://i2p.net/)
[![Yggdrasil · IPv6](docs/badges/yggdrasil.svg)](https://yggdrasil-network.github.io/)
[![License · MIT](docs/badges/license.svg)](LICENSE)

RAM USB — переносная рабочая среда для системного администрирования, сетевой диагностики и аудита безопасности. В основе — Void Linux x86_64 (glibc), runit и Sway на Wayland без XWayland. Firefox открывает отдельные профили для Tor, I2P и Yggdrasil. Инструменты на время работы можно установить через XBPS.

При загрузке dracut копирует сжатый образ с USB в RAM. После извлечения флешки сеанс продолжается. При выключении изменения в системе и домашнем каталоге пропадают. Файлы, записанные на другой диск, остаются на нём.

В [Releases](https://github.com/Aboba-gif/ramusb/releases) доступны исходники. Загрузка полного ISO в QEMU и на физическом компьютере пока не подтверждена. Изоляция браузера и загрузка в RAM проверялись отдельно. [Проверки и запуск в QEMU](docs/testing.md)

## Сборка

Команды выполняются из корня проекта в отдельной виртуальной машине с Void Linux x86_64 **glibc**. Сборка требует прав root и доступа к репозиториям Void. Для корневой системы, кэша пакетов и ISO ориентируйтесь на 12 ГиБ свободного места.

```sh
sudo xbps-install -S git curl gnupg dracut e2fsprogs dosfstools python3
git clone --no-checkout https://github.com/void-linux/void-mklive.git ../void-mklive
bash build.sh --plan
sudo bash build.sh ../void-mklive
```

Пакеты, службы и параметры загрузки перечислены в [build.sh](build.sh). Файлы загрузчиков и ключи XBPS берутся из закреплённой ревизии Void. Проектная копия `mklive.sh` записывает дерево системы в ext3 с помощью `mkfs.ext3 -d` и прерывает сборку при ошибке записи. Настройки runit, Firefox и Sway лежат в `overlay/`. [Исходная ревизия Void](https://github.com/void-linux/void-mklive/tree/92e580a90a5e806649f95b772650f03a598c9f35) · [mklive.sh](build/mklive.sh) · [overlay/](overlay/)

Если Tor Expert Bundle уже скачан, укажите путь к архиву в окружении сборщика. Проверка подписи и контрольной суммы выполняется и при чтении с диска.

```sh
sudo env RAMUSB_EXPERT_BUNDLE="$PWD/../tor-expert-bundle-linux-x86_64-16.0.3.tar.gz" \
    bash build.sh ../void-mklive
```

Скрипт напечатает путь к `ramusb-x86_64.iso`. В том же каталоге `ramusb-build.XXXXXXXX/` появятся `ramusb-x86_64.iso.sha256`, список установленных версий `packages.txt` и сведения о сборщике `builder.txt`. На флешку записывают ISO как образ диска. Запись заменяет прежнее содержимое носителя.

Образ рассчитан на BIOS и UEFI с отключённым Secure Boot.

## Клавиши

Sway открывается под пользователем `anon`. `Super` — обычно клавиша с логотипом Windows. [Конфигурация Sway](overlay/etc/sway/config)

- `Super+Enter` — открыть терминал foot.
- `Super+B` — ввести мосты Tor.
- `Super+T` — открыть Firefox через Tor.
- `Super+I` — открыть Firefox через I2P.
- `Super+Y` — открыть Firefox для Yggdrasil.
- `Super+←/↓/↑/→` — выбрать окно в указанном направлении.
- `Super+F` — включить или выключить полноэкранный режим.
- `Super+Shift+Q` — закрыть выбранное окно.
- `Super+Shift+E` — выйти из Sway.

## Сеть

Проводная сеть получает адрес по DHCP. Каждый запуск Firefox создаёт временный профиль.

**Tor** (`ramusb tor`). У этого экземпляра Firefox отдельное сетевое пространство. Единственный выход — Unix-сокет Tor. Если служба остановится, Firefox потеряет связь. Используется Firefox из Void со своим браузерным отпечатком. [О различиях с Tor Browser](https://support.torproject.org/tor-browser/security/using-tor-with-other-browsers/)

**I2P** (`ramusb i2p`). Firefox отправляет HTTP и HTTPS на прокси i2pd по адресу `127.0.0.1:4444`. У процесса остаётся доступ к системной сети. Сам i2pd может соединяться с пирами уже при загрузке.

**Yggdrasil** (`ramusb ygg`). Firefox использует системную маршрутизацию. Адреса Yggdrasil доступны через `ygg0`, обычные сайты — через основное интернет-соединение.

**Мосты Tor.** Нажмите **Super+B**, вставьте пачку строк и нажмите **Ctrl+D** в начале пустой строки. Ввод скрыт. WebTunnel и obfs4 можно смешивать, префикс `Bridge` необязателен. Импорт из UTF-8 файла выполняется командой `sudo /usr/local/sbin/ramusb-bridges < bridges.txt`. При ошибке в строке сохраняется прежняя конфигурация. Успешный импорт заменяет весь список и перезапускает Tor. До первой загрузки мостов Tor ожидает без сетевых соединений.

**Пиры Yggdrasil.** Запустите `sudo /usr/local/sbin/ramusb-ygg-peer`, вставьте URI пира и нажмите Enter. Команда добавляет один адрес и перезапускает службу. По умолчанию список пуст и поиск соседей через multicast выключен. Пиры текущего сеанса и его ключ хранятся в RAM. Чтобы задать постоянный начальный пир в самом ISO, передайте `--ygg-peer URI` скрипту `build.sh` перед путём к сборщику.

## Пакеты в сеансе

У пользователя `anon` заблокирован пароль. Через `sudo` доступны только импорт мостов и добавление пира, обе команды без аргументов. Для установки инструментов Void во время сеанса есть отдельное окружение в RAM.

```sh
ramusb-pkg install tor nmap
ramusb-pkg run nmap --version
ramusb-pkg shell
```

Формат установки — `ramusb-pkg install СЕТЬ ПАКЕТ [URL]`. Для Tor по умолчанию используется onion-зеркало Lysator. Для I2P укажите URL зеркала Void с доменом `.i2p`, для Yggdrasil — с числовым IPv6-адресом в квадратных скобках. URL должен включать каталог репозитория, обычно `/current`. Для загрузки одних архивов есть `ramusb-fetch` с теми же аргументами. [Onion-зеркала Void](https://docs.voidlinux.org/xbps/repositories/mirrors/tor.html)

Выбранная сеть используется при скачивании. XBPS проверяет пакеты и зависимости из основного репозитория и `nonfree` по доверенным ключам образа. Установка идёт без сети. Запущенный инструмент использует системную сеть от обычного пользователя, со своим домашним каталогом. Окружение сохраняется до выключения.

## Происхождение программ

- Ядро, Firefox, Tor, i2pd и Yggdrasil поставляет Void. XBPS обнаружит подмену архива на зеркале. Уязвимость или закладка, попавшая в официальный пакет до его подписания, пройдёт такую проверку. Зеркало также может отдать старую подписанную версию. Void обновляет пакеты непрерывно. Точные версии конкретной сборки записаны в `packages.txt`. [Репозитории Void](https://docs.voidlinux.org/xbps/repositories/index.html) · [Подписи XBPS](https://docs.voidlinux.org/xbps/repositories/signing.html)
- Транспорт мостов `lyrebird` извлекается из официального Tor Expert Bundle **16.0.3**. Сборщик сверяет SHA-256 архива и подпись Tor Browser Developers. Ключ, подпись и ожидаемая сумма находятся в [build/](build/). Обновления Firefox, ядра и транспорта попадают на флешку при пересборке образа. [Архив Tor Project](https://archive.torproject.org/tor-package-archive/torbrowser/16.0.3/)

## Лицензия

Код RAM USB распространяется по [MIT](LICENSE). Для [mklive.sh](build/mklive.sh) действует BSD-2-Clause. У программ в образе свои лицензии.

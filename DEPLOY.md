# Деплой бота на Oracle Cloud Free Tier

Инструкция для бесплатного хостинга бота 24/7 на Oracle Cloud Always Free (ARM Ampere, 4 vCPU + 24 ГБ RAM пожизненно).

---

## Этап 1. Регистрация Oracle Cloud

1. Зайди на **cloud.oracle.com** → `Sign up for Free Tier`
2. Заполни форму:
   - **Account Type:** Personal
   - **Home Region:** выбери ближайший (Frankfurt, Amsterdam, Stockholm — для РФ/СНГ). **Регион поменять нельзя после создания**
3. Верификация email → ввод адреса
4. Привязка карты (только для верификации, списаний не будет — **всегда проверяй в интерфейсе, что выбран тариф Always Free**)
5. Подожди 5–30 минут активации аккаунта

> ⚠️ **Если отказ при регистрации** — попробуй другую карту (лучше Visa/Mastercard с остатком >$1) или другой регион. Это известная проблема.

---

## Этап 2. Создание VM (Always Free ARM)

1. В консоли Oracle: `Menu → Compute → Instances`
2. Нажми **Create Instance**
3. Настройки:
   - **Name:** `unique-bot`
   - **Image:** Canonical Ubuntu 22.04
   - **Shape:** нажми `Change Shape` → `Ampere` → **VM.Standard.A1.Flex** → укажи **4 OCPU + 24 GB RAM** (можно и меньше: 1 OCPU + 6 GB хватит)
   - **Networking:** оставь дефолт
   - **SSH keys:** выбери `Generate a key pair` → **СКАЧАЙ приватный ключ** (.key) → сохрани в надёжное место, без него не зайдёшь на сервер
4. Нажми **Create**. Через 1–2 минуты VM готова
5. Скопируй **Public IP** инстанса (пригодится)

---

## Этап 3. Подключение по SSH

На macOS:

```bash
# Даём правильные права на ключ (обязательно!)
chmod 600 ~/Downloads/ssh-key-2026-xx-xx.key

# Подключаемся (замени на свой IP и путь к ключу)
ssh -i ~/Downloads/ssh-key-2026-xx-xx.key ubuntu@ВАШ_PUBLIC_IP
```

Первый раз спросит `yes/no` → пиши `yes`.

---

## Этап 4. Установка Docker на сервере

Выполни на сервере:

```bash
# Обновление системы
sudo apt update && sudo apt upgrade -y

# Установка Docker
curl -fsSL https://get.docker.com | sudo sh

# Docker Compose plugin
sudo apt install -y docker-compose-plugin git

# Добавить своего юзера в группу docker, чтоб не писать sudo
sudo usermod -aG docker ubuntu
newgrp docker

# Проверка
docker --version
docker compose version
```

---

## Этап 5. Загрузка кода бота

Самый простой способ — через scp с ноута. Выполни **на ноуте** (из директории с ботом):

```bash
cd /Users/admin/Desktop/уникализатор

# Загружаем весь проект (без venv и tmp)
rsync -avz --exclude 'venv' --exclude 'tmp/*' --exclude '.env' \
  -e "ssh -i ~/Downloads/ssh-key-2026-xx-xx.key" \
  ./ ubuntu@ВАШ_PUBLIC_IP:/home/ubuntu/уникализатор/
```

Или через git — залить код на GitHub, на сервере сделать `git clone`.

---

## Этап 6. Настройка .env на сервере

На сервере:

```bash
cd ~/уникализатор
cp .env.example .env
nano .env
# впиши BOT_TOKEN=твой_токен
# Ctrl+O Enter Ctrl+X
```

---

## Этап 7. Запуск бота

```bash
cd ~/уникализатор
docker compose up -d --build
```

Первая сборка займёт 3–5 минут (скачивается Python + ffmpeg).

Проверить логи:

```bash
docker compose logs -f
```

Должно быть:

```
Bot commands menu registered
Bot started
Run polling for bot @unikatebot ...
```

Готово — бот работает 24/7 🎉

---

## Управление ботом

```bash
cd ~/уникализатор

# Логи в реальном времени
docker compose logs -f

# Перезапуск (после обновления кода)
docker compose up -d --build

# Остановить
docker compose down

# Статус
docker compose ps

# Использование ресурсов
docker stats unique_bot
```

---

## Обновление кода

**Вариант 1: rsync с ноута**

```bash
rsync -avz --exclude 'venv' --exclude 'tmp/*' --exclude '.env' \
  -e "ssh -i ~/Downloads/ssh-key.key" \
  ./ ubuntu@ВАШ_PUBLIC_IP:/home/ubuntu/уникализатор/

ssh -i ~/Downloads/ssh-key.key ubuntu@ВАШ_PUBLIC_IP \
  "cd ~/уникализатор && docker compose up -d --build"
```

**Вариант 2: через git**

На сервере:
```bash
cd ~/уникализатор
git pull
docker compose up -d --build
```

---

## Важные замечания

1. **Пулить `.env` никуда не надо** — токен только на сервере
2. **Если VM «простаивает» 7 дней подряд** — Oracle может её забрать (редко, но бывает). Бот с регулярной активностью не простаивает
3. **Открывать порты не нужно** — бот сам коннектится к api.telegram.org (исходящие соединения разрешены по умолчанию)
4. **Лимит трафика 10 ТБ/мес** — для бота это очень много, хватит с запасом

---

## Если что-то пошло не так

**Бот не отвечает:**
```bash
docker compose logs --tail=50
```

**Ошибка сборки:**
```bash
docker compose build --no-cache
```

**Закончилось место:**
```bash
df -h              # проверить
docker system prune -af   # очистить старые образы
```

**Забыл IP сервера:**
Oracle Console → Compute → Instances → твоя VM → Public IP

---

## Не получилось с Oracle?

Возвращайся, сделаем через **Termux на старом телефоне** или **Fly.io** — расскажу.

# Design

## Context

См. `proposal.md` — Why. Сейчас модель сезона — единственный глобальный статус в `settings`, флаг `users.in_current_season` и одна таблица `assignments` без привязки к сезону. Архив — копирование в `assignments_archive`.

## Goals / Non-Goals

**Goals:**
- Несколько сезонов одновременно, каждый со своим именем, статусом и составом.
- Регистрация с выбором открытого сезона.
- Один незавершённый сезон на пользователя (пока нет рецензии).
- Сохранение текущих данных при миграции.

**Non-Goals:**
- Автоматическое переназначение/перебалансировка между сезонами.
- Массовый перенос старых архивных записей (таблица `assignments_archive` остаётся как есть).
- Гибкие расписания/даты сезонов (только статусы).

## Decisions

### Decision 1: Новая схема БД

- `seasons(id INTEGER PK AUTOINCREMENT, name TEXT, status TEXT DEFAULT 'registration', created_at TEXT)`.
- `season_participants(season_id INTEGER, user_id INTEGER, PRIMARY KEY(season_id, user_id))`.
- `assignments` пересоздаётся с `id` PK и `season_id`, уникальность `(season_id, giver_id)` и `(season_id, receiver_id)`.

**Миграция** (идемпотентно, в `init_db`): если `seasons` пуста, создаём сезон из `settings` (`season_name` и `season_status`), переносим всех `users.in_current_season = 1` в `season_participants`, проставляем `season_id` текущим `assignments`, затем пересобираем `assignments` под новую схему.

### Decision 2: Правило занятости

Пользователь «занят» сезоном S, если: он в `season_participants(S)`, у S статус не `finished`, и у него нет `review_text` во входящей паре сезона S (или пары ещё нет). Если занят — регистрация в другом сезоне отклоняется с пояснением. Завершённый сезон (`finished`) не блокирует.

### Decision 3: Регистрация с выбором

`/start` для свободного пользователя:
- 0 открытых сезонов → «регистрация недоступна»;
- 1 → предлагаем вступить сразу (кнопка);
- N>1 → кнопки со названиями открытых сезонов.

Выбор — callback `join_season:<season_id>`; вступление добавляет запись в `season_participants`. Если пользователь занят — показываем сообщение и не даём кнопок.

### Decision 4: Админ-команды по сезонам

- `/season_new <название>` — создать сезон (registration), вернуть id.
- `/season_list` — id, название, статус.
- `/season_open <id>`, `/season_close <id>` — управление регистрацией.
- `/season_finish <id>` — завершить сезон.
- `/draw <id>` — розыгрыш только по участникам сезона (только если registration закрыта).
- `/participants <id>`, `/all_reviews <id>` — данные сезона.

Старые глобальные команды (`/draw` без id, `/new_season`, `/open_registration` и т.п.) — убираются или заменяются новыми.

### Decision 5: Статус/рецензии без копирования в архив

Завершённый сезон остаётся в `assignments` со своим статусом `finished`. `get_user_reviews`/`get_all_reviews` читают `assignments` + `seasons` (все статусы). Запись в `assignments_archive` больше не производится (таблица остаётся для исторических данных).

## Risks / Trade-offs

- [Пересборка `assignments`] → делать в транзакции с бэкапом БД; при ошибке — откат.
- [Совместимость с открытым change named-seasons] → переносим имя из `settings.season_name` в `seasons.name` при миграции.
- [Старые команды в хелпе] → обновить список команд в `/start`.
- [Пользователь без пары ждёт розыгрыш] → считается занятым (нет рецензии), что соответствует правилу.
- [Бэкапы] → перед миграцией и запуском делать копию `book_santa.db`.

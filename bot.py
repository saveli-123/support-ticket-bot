import asyncio
import os
import sys
import time
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.types import InlineKeyboardButton

# --- КОНФИГУРАЦИЯ ---
API_TOKEN = os.environ['BOT_TOKEN']
GROUP_CHAT_ID = int(os.environ['GROUP_CHAT_ID'])
AUTO_DELETE_HOURS = 24
CHECK_INTERVAL = 60 * 30

# ---------------------

bot = Bot(token=API_TOKEN)
dp = Dispatcher()

# --- ХРАНИЛИЩЕ ---
user_tickets: dict[int, int] = {}
ticket_users: dict[int, int] = {}
ticket_categories: dict[int, str] = {}
pending_ratings: dict[int, int] = {}
awaiting_category: set[int] = set()         # показали категории, ждём выбора
awaiting_message: dict[int, str] = {}       # категория выбрана, ждём текста
closed_topics: dict[int, float] = {}
recently_closed: set[int] = set()           # тикет закрыт — нужно нажать кнопку

stats: dict = {
    "total_tickets": 0,
    "total_ratings": 0,
    "sum_ratings": 0,
    "rating_counts": {1: 0, 2: 0, 3: 0, 4: 0, 5: 0},
}


# --- АВТО-УДАЛЕНИЕ ЗАКРЫТЫХ ТОПИКОВ ---

async def auto_delete_task():
    while True:
        await asyncio.sleep(CHECK_INTERVAL)
        now = time.time()
        to_delete = [
            tid for tid, ts in list(closed_topics.items())
            if now - ts >= AUTO_DELETE_HOURS * 3600
        ]
        for thread_id in to_delete:
            try:
                await bot.delete_forum_topic(chat_id=GROUP_CHAT_ID, message_thread_id=thread_id)
                print(f"Топик {thread_id} удалён автоматически")
            except Exception as e:
                print(f"Ошибка удаления топика {thread_id}: {e}")
            closed_topics.pop(thread_id, None)


# --- КАТЕГОРИИ ---

CATEGORIES = [
    ("💳 Оплата", "cat_pay"),
    ("🔧 Техническая проблема", "cat_tech"),
    ("🚫 Бан / Мут", "cat_ban"),
    ("🔑 Аккаунт / Доступ", "cat_acc"),
    ("📦 Заказ / Товар", "cat_order"),
    ("😠 Жалоба", "cat_complaint"),
    ("💡 Предложение", "cat_idea"),
    ("🤝 Сотрудничество", "cat_collab"),
    ("❓ Другое", "cat_other"),
]


# --- КЛАВИАТУРЫ ---

def get_category_keyboard():
    builder = InlineKeyboardBuilder()
    for label, cb_data in CATEGORIES:
        builder.row(InlineKeyboardButton(text=label, callback_data=cb_data))
    return builder.as_markup()

def get_new_ticket_keyboard(user_id: int):
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="📝 Новый тикет", callback_data=f"new_ticket_{user_id}"))
    return builder.as_markup()

def get_admin_keyboard(user_id: int):
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔓 Разбан", callback_data=f"unban_{user_id}"))
    builder.row(InlineKeyboardButton(text="🔊 Размут", callback_data=f"unmute_{user_id}"))
    builder.row(InlineKeyboardButton(text="♾ Размут (навсегда)", callback_data=f"perm_unmute_{user_id}"))
    builder.row(InlineKeyboardButton(text="🔒 Закрыть тикет", callback_data=f"close_{user_id}"))
    return builder.as_markup()

def get_rating_keyboard(user_id: int):
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="⭐1", callback_data=f"rate_1_{user_id}"),
        InlineKeyboardButton(text="⭐2", callback_data=f"rate_2_{user_id}"),
        InlineKeyboardButton(text="⭐3", callback_data=f"rate_3_{user_id}"),
        InlineKeyboardButton(text="⭐4", callback_data=f"rate_4_{user_id}"),
        InlineKeyboardButton(text="⭐5", callback_data=f"rate_5_{user_id}"),
    )
    return builder.as_markup()


# --- ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ---

async def create_ticket(user_id: int, user: types.User, category: str, first_msg_id: int, first_chat_id: int):
    try:
        topic = await bot.create_forum_topic(
            chat_id=GROUP_CHAT_ID,
            name=f"{category} | {user.full_name}"
        )
        thread_id = topic.message_thread_id
        user_tickets[user_id] = thread_id
        ticket_users[thread_id] = user_id
        ticket_categories[thread_id] = category
        stats["total_tickets"] += 1

        await bot.send_message(
            chat_id=GROUP_CHAT_ID,
            message_thread_id=thread_id,
            text=(
                f"📩 <b>Новый тикет</b>\n"
                f"📂 Категория: <b>{category}</b>\n"
                f"👤 Пользователь: {user.mention_html()}\n"
                f"🆔 ID: <code>{user_id}</code>"
            ),
            reply_markup=get_admin_keyboard(user_id),
            parse_mode="HTML"
        )
        await bot.copy_message(
            chat_id=GROUP_CHAT_ID,
            message_thread_id=thread_id,
            from_chat_id=first_chat_id,
            message_id=first_msg_id
        )
        return thread_id
    except Exception as e:
        print(f"Ошибка создания топика: {e}")
        return None


async def close_ticket(user_id: int, thread_id: int, with_rating: bool = False):
    ticket_users.pop(thread_id, None)
    user_tickets.pop(user_id, None)
    ticket_categories.pop(thread_id, None)
    awaiting_category.discard(user_id)
    awaiting_message.pop(user_id, None)
    recently_closed.add(user_id)

    if with_rating:
        pending_ratings[user_id] = thread_id
        closed_topics[thread_id] = time.time()
        try:
            await bot.send_message(
                chat_id=user_id,
                text=(
                    "Пожалуйста, оцените качество поддержки,\n"
                    "после чего тикет будет закрыт:"
                ),
                reply_markup=get_rating_keyboard(user_id)
            )
        except Exception:
            pass
    else:
        try:
            await bot.close_forum_topic(chat_id=GROUP_CHAT_ID, message_thread_id=thread_id)
        except Exception:
            pass
        closed_topics[thread_id] = time.time()
        try:
            await bot.send_message(
                chat_id=user_id,
                text=(
                    "✅ Ваш тикет был закрыт оператором.\n"
                    "От имени технической поддержки — спасибо за обращение!\n\n"
                    "Если хотите открыть новый тикет — нажмите кнопку:"
                ),
                reply_markup=get_new_ticket_keyboard(user_id)
            )
        except Exception:
            pass


# --- КОМАНДЫ ---

async def show_categories(chat_id: int, user_id: int):
    awaiting_category.add(user_id)
    awaiting_message.pop(user_id, None)
    await bot.send_message(
        chat_id=chat_id,
        text="📂 Выберите категорию вашего обращения:",
        reply_markup=get_category_keyboard()
    )


@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    if message.chat.type != "private":
        return
    user_id = message.from_user.id

    if user_id in user_tickets:
        await message.answer("📬 У вас уже есть открытый тикет. Напишите сообщение — оно будет отправлено в поддержку.")
        return

    if user_id in recently_closed:
        await message.answer("⬆️ Нажмите кнопку «📝 Новый тикет» выше, чтобы открыть новое обращение.")
        return

    if user_id in awaiting_category:
        await message.answer("⬆️ Пожалуйста, выберите категорию из кнопок выше.")
        return

    if user_id in awaiting_message:
        cat = awaiting_message[user_id]
        await message.answer(f"📂 Категория уже выбрана: <b>{cat}</b>\n\nНапишите ваше обращение:", parse_mode="HTML")
        return

    await message.answer("👋 Добро пожаловать в службу поддержки!")
    await show_categories(message.chat.id, user_id)


# --- СООБЩЕНИЯ ОТ ПОЛЬЗОВАТЕЛЕЙ (личка) ---

@dp.message(F.chat.type == "private")
async def handle_user_message(message: types.Message):
    user_id = message.from_user.id

    # Есть активный тикет — пересылаем сообщение
    if user_id in user_tickets:
        try:
            await bot.copy_message(
                chat_id=GROUP_CHAT_ID,
                message_thread_id=user_tickets[user_id],
                from_chat_id=message.chat.id,
                message_id=message.message_id
            )
            await message.answer("✉️ Сообщение отправлено в поддержку. Ожидайте ответа.")
        except Exception as e:
            await message.answer("⚠️ Не удалось отправить сообщение. Попробуйте ещё раз.")
            print(f"Ошибка пересылки: {e}")
        return

    # Ожидание выбора категории — напоминаем
    if user_id in awaiting_category:
        await message.answer("⬆️ Пожалуйста, сначала выберите категорию из кнопок выше.")
        return

    # Категория выбрана — создаём тикет с этим сообщением
    if user_id in awaiting_message:
        category = awaiting_message.pop(user_id)
        thread_id = await create_ticket(
            user_id=user_id,
            user=message.from_user,
            category=category,
            first_msg_id=message.message_id,
            first_chat_id=message.chat.id,
        )
        if thread_id:
            await message.answer("📬 Тикет открыт! Мы скоро ответим.")
        else:
            await message.answer("⚠️ Не удалось создать тикет. Попробуйте позже.")
        return

    # Тикет закрыт — нужно нажать кнопку «Новый тикет»
    if user_id in recently_closed:
        await message.answer(
            "⬆️ Нажмите кнопку «📝 Новый тикет» выше, чтобы открыть новое обращение."
        )
        return

    # Первое обращение — показываем выбор категории
    await show_categories(message.chat.id, user_id)


# --- ВЫБОР КАТЕГОРИИ ---

@dp.callback_query(F.data.startswith("cat_"))
async def cb_select_category(callback: types.CallbackQuery):
    user_id = callback.from_user.id

    if user_id in user_tickets:
        await callback.answer("У вас уже есть открытый тикет.", show_alert=True)
        return

    if user_id not in awaiting_category:
        await callback.answer("Начните новый тикет через кнопку.", show_alert=True)
        return

    category_map = {cb_data: label for label, cb_data in CATEGORIES}
    category = category_map.get(callback.data, "❓ Другое")

    awaiting_category.discard(user_id)
    awaiting_message[user_id] = category

    await callback.message.edit_text(
        f"📂 Категория выбрана: <b>{category}</b>\n\nТеперь напишите ваше обращение:",
        parse_mode="HTML"
    )
    await callback.answer()


# --- КНОПКА "НОВЫЙ ТИКЕТ" ---

@dp.callback_query(F.data.startswith("new_ticket_"))
async def cb_new_ticket(callback: types.CallbackQuery):
    user_id = int(callback.data.split("_")[2])

    if user_id in user_tickets:
        await callback.answer("У вас уже есть открытый тикет.", show_alert=True)
        return

    recently_closed.discard(user_id)
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.answer()
    await show_categories(callback.message.chat.id, user_id)


# --- РЕЙТИНГ ---

@dp.callback_query(F.data.startswith("rate_"))
async def cb_rate(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    
    if user_id not in pending_ratings:
        await callback.answer("Оценка уже не доступна.", show_alert=True)
        return
    
    parts = callback.data.split("_")
    rating = int(parts[1])
    
    thread_id = pending_ratings.pop(user_id, None)
    stats["total_ratings"] += 1
    stats["sum_ratings"] += rating
    stats["rating_counts"][rating] += 1
    
    recently_closed.add(user_id)
    closed_topics[thread_id] = time.time()
    
    try:
        await bot.close_forum_topic(chat_id=GROUP_CHAT_ID, message_thread_id=thread_id)
    except Exception:
        pass
    
    try:
        await bot.send_message(
            chat_id=user_id,
            text=(
                "✅ Спасибо за вашу оценку!\n"
                "Ваш тикет был закрыт.\n"
                "От имени технической поддержки — спасибо за обращение!\n\n"
                "Если хотите открыть новый тикет — нажмите кнопку:"
            ),
            reply_markup=get_new_ticket_keyboard(user_id)
        )
    except Exception:
        pass
    
    await callback.answer("✅ Оценка принята!")


# --- ГРУППОВЫЕ КОМАНДЫ ---

@dp.message(Command("close"), F.chat.id == GROUP_CHAT_ID, F.message_thread_id)
async def cmd_close(message: types.Message):
    thread_id = message.message_thread_id

    # Активный тикет
    if thread_id in ticket_users:
        user_id = ticket_users[thread_id]
        await close_ticket(user_id, thread_id, with_rating=False)
        await message.reply("✅ Тикет закрыт.")
        return

    # Тикет ждёт оценки (после /done) — принудительно закрываем
    user_id = next((uid for uid, tid in pending_ratings.items() if tid == thread_id), None)
    if user_id:
        pending_ratings.pop(user_id, None)
        recently_closed.add(user_id)
        try:
            await bot.close_forum_topic(chat_id=GROUP_CHAT_ID, message_thread_id=thread_id)
        except Exception:
            pass
        try:
            await bot.send_message(
                chat_id=user_id,
                text=(
                    "✅ Ваш тикет был закрыт оператором.\n"
                    "От имени технической поддержки — спасибо за обращение!\n\n"
                    "Если хотите открыть новый тикет — нажмите кнопку:"
                ),
                reply_markup=get_new_ticket_keyboard(user_id)
            )
        except Exception:
            pass
        await message.reply("✅ Тикет принудительно закрыт (оценка отменена).")
        return

    await message.reply("❌ Этот топик не является активным тикетом.")


@dp.message(Command("done"), F.chat.id == GROUP_CHAT_ID, F.message_thread_id)
async def cmd_done(message: types.Message):
    thread_id = message.message_thread_id
    if thread_id not in ticket_users:
        await message.reply("Этот топик не является активным тикетом.")
        return
    user_id = ticket_users[thread_id]
    await close_ticket(user_id, thread_id, with_rating=True)
    await message.reply("✅ Тикет закрыт. Пользователю отправлен запрос на оценку.")


@dp.message(Command("restart"), F.chat.id == GROUP_CHAT_ID)
async def cmd_restart(message: types.Message):
    await message.reply("🔄 Бот перезапускается...")
    await asyncio.sleep(1)
    sys.exit(0)


@dp.message(Command("closeall"), F.chat.id == GROUP_CHAT_ID)
async def cmd_closeall(message: types.Message):
    closed = 0

    # Закрываем все активные тикеты
    for user_id, thread_id in list(user_tickets.items()):
        ticket_users.pop(thread_id, None)
        user_tickets.pop(user_id, None)
        ticket_categories.pop(thread_id, None)
        awaiting_category.discard(user_id)
        awaiting_message.pop(user_id, None)
        recently_closed.add(user_id)
        closed_topics[thread_id] = time.time()
        try:
            await bot.close_forum_topic(chat_id=GROUP_CHAT_ID, message_thread_id=thread_id)
        except Exception:
            pass
        try:
            await bot.send_message(
                chat_id=user_id,
                text=(
                    "✅ Ваш тикет был закрыт оператором.\n"
                    "От имени технической поддержки — спасибо за обращение!\n\n"
                    "Если хотите открыть новый тикет — нажмите кнопку:"
                ),
                reply_markup=get_new_ticket_keyboard(user_id)
            )
        except Exception:
            pass
        closed += 1

    # Закрываем все тикеты ожидающие оценки
    for user_id, thread_id in list(pending_ratings.items()):
        pending_ratings.pop(user_id, None)
        recently_closed.add(user_id)
        closed_topics[thread_id] = time.time()
        try:
            await bot.close_forum_topic(chat_id=GROUP_CHAT_ID, message_thread_id=thread_id)
        except Exception:
            pass
        try:
            await bot.send_message(
                chat_id=user_id,
                text=(
                    "✅ Ваш тикет был закрыт оператором.\n"
                    "От имени технической поддержки — спасибо за обращение!\n\n"
                    "Если хотите открыть новый тикет — нажмите кнопку:"
                ),
                reply_markup=get_new_ticket_keyboard(user_id)
            )
        except Exception:
            pass
        closed += 1

    if closed:
        await message.reply(f"✅ Закрыто тикетов: <b>{closed}</b>", parse_mode="HTML")
    else:
        await message.reply("ℹ️ Нет активных тикетов для закрытия.")


# --- ЗАПУСК БОТА ---

async def main():
    print("🤖 Бот запущен...")
    
    # Запускаем фоновую задачу автоудаления
    asyncio.create_task(auto_delete_task())
    
    # Запускаем бот
    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n✋ Бот остановлен")
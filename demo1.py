import logging
import sqlite3
import random
from datetime import datetime, timedelta

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

# ----- CẤU HÌNH -----
BOT_TOKEN = "7869823490:AAGrU2NTMftQSa0FMaF63r7Fb_IGzJ2CN3E"  # <-- Thay token thật vào đây
ADMIN_IDS = [6611733744]           # Thay id admin nếu cần
MIN_BET = 1000
MAX_BET = 10_000_000

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ----- DB -----
DB_PATH = "taixiu.db"


def init_db():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            balance INTEGER DEFAULT 0,
            total_bet INTEGER DEFAULT 0,
            total_win INTEGER DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            amount INTEGER,
            type TEXT,
            status TEXT DEFAULT 'pending',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS game_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            bet_type TEXT,
            bet_amount INTEGER,
            dice1 INTEGER,
            dice2 INTEGER,
            dice3 INTEGER,
            result TEXT,
            win_amount INTEGER,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS promo_codes (
            code TEXT PRIMARY KEY,
            amount INTEGER,
            max_uses INTEGER,
            used_count INTEGER DEFAULT 0,
            expires_at DATETIME,
            created_by INTEGER
        )
        """
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS promo_usage (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            code TEXT,
            used_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.commit()
    conn.close()


def get_db_connection():
    return sqlite3.connect(DB_PATH)


def get_user(user_id, username=None):
    """
    Trả về tuple user tương tự SELECT * FROM users
    Nếu user chưa tồn tại sẽ tạo mới với balance = 0
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
    user = cursor.fetchone()
    if not user:
        cursor.execute(
            "INSERT INTO users (user_id, username, balance, created_at) VALUES (?, ?, ?, ?)",
            (user_id, username, 0, datetime.now()),
        )
        conn.commit()
        cursor.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
        user = cursor.fetchone()
    conn.close()
    return user


def update_balance(user_id, amount):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amount, user_id))
    conn.commit()
    conn.close()


# ----- HANDLERS -----

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    user_row = get_user(user.id, user.username)
    balance = user_row[2]  # index 2 là balance

    keyboard = [
        [InlineKeyboardButton("🎲 Chơi Tài Xỉu", callback_data="play_game")],
        [
            InlineKeyboardButton("💰 Nạp Tiền", callback_data="deposit"),
            InlineKeyboardButton("💳 Lịch Sử Giao Dịch", callback_data="transaction_history"),
        ],
        [
            InlineKeyboardButton("📊 Bảng Xếp Hạng", callback_data="leaderboard"),
            InlineKeyboardButton("📋 Lịch Sử Chơi", callback_data="game_history_menu"),
        ],
        [InlineKeyboardButton("🎁 Nhập Code Khuyến Mãi", callback_data="enter_promo_code")],
    ]

    if user.id in ADMIN_IDS:
        keyboard.append([InlineKeyboardButton("👑 Admin Panel", callback_data="admin_panel")])

    reply_markup = InlineKeyboardMarkup(keyboard)

    await update.message.reply_text(
        f"🎰 Chào mừng đến với Tài Xỉu Sic Bo!\n\n"
        f"💰 Số dư: {balance:,} VNĐ\n\n"
        f"Chọn chức năng bên dưới:",
        reply_markup=reply_markup,
    )


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data

    # Một số handler dùng query (CallbackQuery), ta chuyển tiếp update + context
    if data == "play_game":
        await show_game_menu(update, context)
    elif data == "deposit":
        await request_deposit(update, context)
    elif data == "transaction_history":
        await show_transaction_history(update, context)
    elif data == "leaderboard":
        await show_leaderboard(update, context)
    elif data == "game_history_menu":
        await show_game_history_menu(update, context)
    elif data == "enter_promo_code":
        await request_promo_code(update, context)
    elif data == "admin_panel":
        await show_admin_panel(update, context)
    elif data.startswith("bet_"):
        await handle_bet(update, context)
    elif data.startswith("approve_"):
        await handle_approval(update, context)
    elif data.startswith("reject_"):
        await handle_rejection(update, context)
    elif data == "view_pending_deposits":
        await view_pending_deposits(update, context)
    elif data == "main_menu":
        # Quay về menu chính
        # Nếu là callback, ta sửa message; nếu là chat, gọi start
        await show_main_menu(update, context)
    else:
        # Nếu callback chưa được xử lý
        await query.edit_message_text("Tính năng đang phát triển hoặc không hợp lệ.")


async def show_main_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # Nếu cập nhật từ callback_query
    if update.callback_query:
        # gọi lại start bằng cách giả tạo message.reply_text thông qua context
        user = update.effective_user
        # tạo một message trả về cho user
        await update.callback_query.message.reply_text("Quay về menu chính, gõ /start để xem menu.")


async def show_game_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # đây có thể nhận callback query
    query = update.callback_query
    keyboard = [
        [InlineKeyboardButton("🎲 TÀI (12-17)", callback_data="bet_tai")],
        [InlineKeyboardButton("⚫ XỈU (4-11)", callback_data="bet_xiu")],
        [InlineKeyboardButton("🔙 Quay lại", callback_data="main_menu")],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    if query:
        await query.edit_message_text(
            "🎰 CHỌN CỬA CƯỢC:\n\n"
            "🎲 TÀI: Tổng 3 xúc xắc từ 12-17\n"
            "⚫ XỈU: Tổng 3 xúc xắc từ 4-11\n\n"
            "Tỷ lệ thắng: 1:1",
            reply_markup=reply_markup,
        )


async def handle_bet(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Khi user click bet_tai hoặc bet_xiu - lưu loại cược vào user_data và yêu cầu nhập số tiền"""
    query = update.callback_query
    user = query.from_user
    user_row = get_user(user.id, user.username)
    bet_type = query.data.split("_", 1)[1]  # 'tai' hoặc 'xiu'
    context.user_data["current_bet_type"] = bet_type
    await query.edit_message_text(
        f"Bạn đang đặt cược {bet_type.upper()}\n\n"
        f"Số dư hiện tại: {user_row[2]:,} VNĐ\n"
        f"Vui lòng nhập số tiền cược ({MIN_BET:,} - {MAX_BET:,} VNĐ):"
    )


async def handle_bet_amount(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    user_row = get_user(user.id, user.username)
    try:
        amount_text = update.message.text.replace(",", "").strip()
        amount = int(amount_text)
        if amount < MIN_BET:
            await update.message.reply_text(f"Số tiền tối thiểu là {MIN_BET:,} VNĐ")
            return
        if amount > MAX_BET:
            await update.message.reply_text(f"Số tiền tối đa là {MAX_BET:,} VNĐ")
            return
        if amount > user_row[2]:
            await update.message.reply_text("Số dư không đủ!")
            return

        dice1 = random.randint(1, 6)
        dice2 = random.randint(1, 6)
        dice3 = random.randint(1, 6)
        total = dice1 + dice2 + dice3
        bet_type = context.user_data.get("current_bet_type")
        win = False

        # Xác định thắng
        if bet_type == "tai" and 12 <= total <= 17:
            win = True
        elif bet_type == "xiu" and 4 <= total <= 11:
            win = True

        conn = get_db_connection()
        cursor = conn.cursor()

        if win:
            win_amount = amount  # trả 1:1
            cursor.execute(
                "UPDATE users SET balance = balance + ?, total_bet = total_bet + ?, total_win = total_win + ? WHERE user_id = ?",
                (win_amount, amount, win_amount, user.id),
            )
            result_text = "🎉 THẮNG!"
        else:
            win_amount = -amount
            cursor.execute(
                "UPDATE users SET balance = balance - ?, total_bet = total_bet + ? WHERE user_id = ?",
                (amount, amount, user.id),
            )
            result_text = "💸 THUA!"

        cursor.execute(
            """
            INSERT INTO game_history (user_id, bet_type, bet_amount, dice1, dice2, dice3, result, win_amount)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (user.id, bet_type, amount, dice1, dice2, dice3, result_text, win_amount),
        )

        conn.commit()

        # Lấy lại số dư mới để hiển thị chính xác
        cursor.execute("SELECT balance FROM users WHERE user_id = ?", (user.id,))
        new_balance = cursor.fetchone()[0]
        conn.close()

        result_message = (
            f"🎲 KẾT QUẢ:\n"
            f"Xúc xắc: {dice1} 🎲 | {dice2} 🎲 | {dice3} 🎲\n"
            f"Tổng: {total} điểm\n"
            f"Cược: {bet_type.upper()}\n"
            f"Tiền cược: {amount:,} VNĐ\n"
            f"Kết quả: {result_text}\n"
            f"Số dư mới: {new_balance:,} VNĐ"
        )

        keyboard = [
            [InlineKeyboardButton("🎲 Chơi lại", callback_data="play_game"), InlineKeyboardButton("📋 Lịch sử", callback_data="game_history_menu")],
            [InlineKeyboardButton("🔙 Menu chính", callback_data="main_menu")],
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await update.message.reply_text(result_message, reply_markup=reply_markup)

        # xóa current_bet_type sau khi chơi xong
        context.user_data.pop("current_bet_type", None)

    except ValueError:
        await update.message.reply_text("Vui lòng nhập số tiền hợp lệ!")


async def request_deposit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.edit_message_text(
        "💰 NẠP TIỀN\n\n"
        "Vui lòng chuyển khoản và gửi số tiền (chỉ ghi số). Sau đó gửi ảnh chụp màn hình cho Admin.\n"
        "Định dạng: Số_tiền (ví dụ: 1000000)\n"
    )


async def handle_deposit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    try:
        amount_text = update.message.text.replace(",", "").strip()
        amount = int(amount_text)
        if amount <= 0:
            await update.message.reply_text("Số tiền phải lớn hơn 0!")
            return

        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("INSERT INTO transactions (user_id, amount, type) VALUES (?, ?, ?)", (user.id, amount, "deposit"))
        conn.commit()
        conn.close()

        # gửi thông báo tới admin
        for admin_id in ADMIN_IDS:
            try:
                keyboard = [
                    [InlineKeyboardButton("✅ Duyệt", callback_data=f"approve_{user.id}_{amount}"),
                     InlineKeyboardButton("❌ Từ chối", callback_data=f"reject_{user.id}_{amount}")]
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)
                await context.bot.send_message(
                    admin_id,
                    f"🔄 YÊU CẦU NẠP TIỀN\n\nUser: @{user.username}\nID: {user.id}\nSố tiền: {amount:,} VNĐ",
                    reply_markup=reply_markup,
                )
            except Exception as e:
                logger.error(f"Không thể gửi thông báo cho admin {admin_id}: {e}")

        await update.message.reply_text(f"✅ Đã gửi yêu cầu nạp {amount:,} VNĐ. Vui lòng chờ admin duyệt.")
    except ValueError:
        # Không phải số -> có thể là code hoặc text khác
        await update.message.reply_text("Vui lòng nhập số tiền hợp lệ!")


async def handle_approval(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Callback data: approve_<user_id>_<amount>
    """
    query = update.callback_query
    data = query.data
    try:
        _, user_id_str, amount_str = data.split("_", 2)
        user_id = int(user_id_str)
        amount = int(amount_str)
    except Exception:
        await query.edit_message_text("Dữ liệu không hợp lệ.")
        return

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE transactions SET status = ? WHERE user_id = ? AND amount = ? AND type = ? AND status = ?",
        ("approved", user_id, amount, "deposit", "pending"),
    )
    cursor.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amount, user_id))
    conn.commit()
    conn.close()

    try:
        await context.bot.send_message(
            user_id,
            f"✅ Nạp tiền thành công!\nSố tiền: {amount:,} VNĐ\nĐã được cộng vào tài khoản."
        )
    except Exception as e:
        logger.error(f"Không thể gửi thông báo cho user {user_id}: {e}")

    await query.edit_message_text(f"✅ Đã duyệt nạp {amount:,} VNĐ cho user {user_id}")


async def handle_rejection(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Callback data: reject_<user_id>_<amount>
    """
    query = update.callback_query
    data = query.data
    try:
        _, user_id_str, amount_str = data.split("_", 2)
        user_id = int(user_id_str)
        amount = int(amount_str)
    except Exception:
        await query.edit_message_text("Dữ liệu không hợp lệ.")
        return

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE transactions SET status = ? WHERE user_id = ? AND amount = ? AND type = ? AND status = ?",
        ("rejected", user_id, amount, "deposit", "pending"),
    )
    conn.commit()
    conn.close()

    try:
        await context.bot.send_message(
            user_id,
            f"❌ Yêu cầu nạp tiền bị từ chối!\nSố tiền: {amount:,} VNĐ\nVui lòng liên hệ admin để biết thêm chi tiết."
        )
    except Exception as e:
        logger.error(f"Không thể gửi thông báo cho user {user_id}: {e}")

    await query.edit_message_text(f"❌ Đã từ chối nạp {amount:,} VNĐ cho user {user_id}")


async def show_leaderboard(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT username, total_win, balance FROM users ORDER BY total_win DESC LIMIT 10")
    top_players = cursor.fetchall()
    conn.close()

    leaderboard_text = "🏆 BẢNG XẾP HẠNG\n\n"
    for i, (username, total_win, balance) in enumerate(top_players, 1):
        if not username:
            username = f"User{i}"
        leaderboard_text += f"{i}. {username}\n"
        leaderboard_text += f"   🏆 Thắng: {total_win:,} VNĐ\n"
        leaderboard_text += f"   💰 Balance: {balance:,} VNĐ\n\n"

    keyboard = [[InlineKeyboardButton("🔙 Quay lại", callback_data="main_menu")]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    if query:
        await query.edit_message_text(leaderboard_text, reply_markup=reply_markup)


async def show_game_history_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT bet_type, bet_amount, dice1, dice2, dice3, result, win_amount, created_at
        FROM game_history
        WHERE user_id = ?
        ORDER BY created_at DESC
        LIMIT 10
        """,
        (user_id,),
    )
    history = cursor.fetchall()
    conn.close()

    history_text = "📋 LỊCH SỬ CHƠI (10 gần nhất)\n\n"
    for game in history:
        bet_type, bet_amount, d1, d2, d3, result, win_amount, created_at = game
        history_text += f"🎲 {bet_type.upper()} | {bet_amount:,} VNĐ\n"
        history_text += f"Xúc xắc: {d1}-{d2}-{d3} | {result}\n"
        history_text += f"Thắng/Thua: {win_amount:,} VNĐ\n"
        history_text += f"Thời gian: {created_at}\n\n"

    keyboard = [[InlineKeyboardButton("🔙 Quay lại", callback_data="main_menu")]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    if query:
        await query.edit_message_text(history_text, reply_markup=reply_markup)


async def show_transaction_history(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT type, amount, status, created_at
        FROM transactions
        WHERE user_id = ?
        ORDER BY created_at DESC
        LIMIT 10
        """,
        (user_id,),
    )
    transactions = cursor.fetchall()
    conn.close()

    history_text = "💳 LỊCH SỬ GIAO DỊCH\n\n"
    for trans in transactions:
        trans_type, amount, status, created_at = trans
        status_icon = "✅" if status == "approved" else "🔄" if status == "pending" else "❌"
        history_text += f"{status_icon} {trans_type.upper()}: {amount:,} VNĐ\n"
        history_text += f"Trạng thái: {status}\n"
        history_text += f"Thời gian: {created_at}\n\n"

    keyboard = [[InlineKeyboardButton("🔙 Quay lại", callback_data="main_menu")]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    if query:
        await query.edit_message_text(history_text, reply_markup=reply_markup)


async def request_promo_code(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.edit_message_text("🎁 NHẬP CODE KHUYẾN MÃI\n\nVui lòng nhập mã khuyến mãi:")


async def handle_promo_code(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    code = update.message.text.upper().strip()

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT code, amount, max_uses, used_count, expires_at, created_by FROM promo_codes WHERE code = ?", (code,))
    promo = cursor.fetchone()
    if not promo:
        await update.message.reply_text("❌ Mã khuyến mãi không tồn tại!")
        conn.close()
        return

    code_text, amount, max_uses, used_count, expires_at, created_by = promo
    if expires_at:
        try:
            expires_dt = datetime.strptime(expires_at, "%Y-%m-%d %H:%M:%S")
            if datetime.now() > expires_dt:
                await update.message.reply_text("❌ Mã khuyến mãi đã hết hạn!")
                conn.close()
                return
        except Exception:
            # nếu format khác, bỏ qua
            pass

    if max_uses is not None and used_count is not None and max_uses and used_count >= max_uses:
        await update.message.reply_text("❌ Mã khuyến mãi đã hết lượt sử dụng!")
        conn.close()
        return

    cursor.execute("SELECT * FROM promo_usage WHERE user_id = ? AND code = ?", (user.id, code))
    if cursor.fetchone():
        await update.message.reply_text("❌ Bạn đã sử dụng mã này rồi!")
        conn.close()
        return

    cursor.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (amount, user.id))
    cursor.execute("UPDATE promo_codes SET used_count = used_count + 1 WHERE code = ?", (code,))
    cursor.execute("INSERT INTO promo_usage (user_id, code) VALUES (?, ?)", (user.id, code))
    conn.commit()
    conn.close()

    await update.message.reply_text(f"✅ Nhập mã thành công!\n🎁 Nhận được: {amount:,} VNĐ\nMã: {code}")


async def show_admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query.from_user.id not in ADMIN_IDS:
        await query.answer("Bạn không có quyền truy cập!", show_alert=True)
        return

    keyboard = [
        [InlineKeyboardButton("📊 Thống kê", callback_data="admin_stats"),
         InlineKeyboardButton("🔄 Duyệt nạp tiền", callback_data="view_pending_deposits")],
        [InlineKeyboardButton("🎁 Tạo mã KM", callback_data="create_promo_code")],
        [InlineKeyboardButton("🔙 Menu chính", callback_data="main_menu")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await query.edit_message_text("👑 ADMIN PANEL\n\nChọn chức năng quản lý:", reply_markup=reply_markup)


async def view_pending_deposits(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query.from_user.id not in ADMIN_IDS:
        await query.answer("Bạn không có quyền!", show_alert=True)
        return

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT t.user_id, u.username, t.amount, t.created_at
        FROM transactions t
        LEFT JOIN users u ON t.user_id = u.user_id
        WHERE t.type = ? AND t.status = ?
        ORDER BY t.created_at DESC
        """,
        ("deposit", "pending"),
    )
    pending_deposits = cursor.fetchall()
    conn.close()

    if not pending_deposits:
        await query.edit_message_text("📭 Không có yêu cầu nạp tiền nào đang chờ!")
        return

    # Gửi từng yêu cầu để admin duyệt
    for user_id, username, amount, created_at in pending_deposits:
        if not username:
            username = f"User{user_id}"
        deposits_text = f"👤 {username} (ID: {user_id})\n💰 {amount:,} VNĐ\n⏰ {created_at}\n"
        keyboard = [
            [InlineKeyboardButton("✅ Duyệt", callback_data=f"approve_{user_id}_{amount}"),
             InlineKeyboardButton("❌ Từ chối", callback_data=f"reject_{user_id}_{amount}")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.message.reply_text(deposits_text, reply_markup=reply_markup)


async def create_promo_code(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # Dùng /createpromo CODE AMOUNT [max_uses] [days_valid]
    if update.effective_user.id not in ADMIN_IDS:
        await update.message.reply_text("Bạn không có quyền sử dụng lệnh này.")
        return

    parts = update.message.text.split()
    if len(parts) < 3:
        await update.message.reply_text("Sử dụng: /createpromo CODE SỐ_TIỀN [SỐ_LẦN] [SỐ_NGÀY]")
        return

    try:
        code = parts[1].upper()
        amount = int(parts[2])
        max_uses = int(parts[3]) if len(parts) > 3 else None
        days_valid = int(parts[4]) if len(parts) > 4 else 30
        expires_at = (datetime.now() + timedelta(days=days_valid)).strftime("%Y-%m-%d %H:%M:%S")

        conn = get_db_connection()
        cursor = conn.cursor()
        try:
            cursor.execute(
                "INSERT INTO promo_codes (code, amount, max_uses, expires_at, created_by) VALUES (?, ?, ?, ?, ?)",
                (code, amount, max_uses, expires_at, update.effective_user.id),
            )
            conn.commit()
            await update.message.reply_text(
                f"✅ Đã tạo mã khuyến mãi:\n🎁 Mã: {code}\n💰 Giá trị: {amount:,} VNĐ\n📊 Số lần: {max_uses or 'Không giới hạn'}\n⏰ HSD: {expires_at}"
            )
        except sqlite3.IntegrityError:
            await update.message.reply_text("❌ Mã đã tồn tại!")
        finally:
            conn.close()
    except ValueError:
        await update.message.reply_text("❌ Định dạng không hợp lệ!")


async def main_menu_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await start(update, context)


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Xử lý mọi tin nhắn text từ user:
    - Nếu user đang ở bước đặt cược (current_bet_type) -> handle_bet_amount
    - Nếu message là số -> handle_deposit
    - Nếu message dài (giả sử là mã promo) -> handle_promo_code
    """
    text = update.message.text.strip()
    user = update.effective_user

    # Nếu user đang đặt cược
    if context.user_data.get("current_bet_type"):
        await handle_bet_amount(update, context)
        return

    # Nếu là số => coi như yêu cầu nạp
    try:
        _ = int(text.replace(",", ""))
        await handle_deposit(update, context)
        return
    except ValueError:
        pass

    # Nếu là kí tự ngắn (0-20) xem như cố gắng nhập promo (vẫn xử lý)
    if len(text) <= 20:
        await handle_promo_code(update, context)
        return

    # Mặc định
    await update.message.reply_text("Vui lòng sử dụng menu (nhấn /start) hoặc nhập lệnh hợp lệ.")


def main():
    init_db()
    application = Application.builder().token(BOT_TOKEN).build()

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("createpromo", create_promo_code))
    application.add_handler(CommandHandler("main", main_menu_command))
    application.add_handler(CallbackQueryHandler(handle_callback))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    logger.info("Bot đang chạy...")
    application.run_polling()


if __name__ == "__main__":
    main()
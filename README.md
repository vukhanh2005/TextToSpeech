# Text to Speech Desktop

Ứng dụng desktop cá nhân dùng PySide6 để gọi API Text-to-Speech và lưu file âm thanh.

## Cài đặt

Yêu cầu Python 3.12 trở lên.

```powershell
python -m pip install -r requirements.txt
```

Tạo hoặc cập nhật `.env`:

```env
API_KEY=your-api-key
URL=https://api.shopaikey.com/tts/openai/speech
```

## Chạy

```powershell
python main.py
```

Ứng dụng lưu cấu hình giao diện trong `settings.json`, lịch sử trong `history.json`,
log xoay vòng trong `logs/app.log` và audio chưa lưu trong `temp/`.

## Kiểm thử

```powershell
python -m unittest discover -v
```

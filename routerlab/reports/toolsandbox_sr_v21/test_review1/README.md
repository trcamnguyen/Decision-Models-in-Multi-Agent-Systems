# ToolSandbox test 73 · Single, M2 và M4

[Thiết kế đã khóa](../../../docs/TOOLSANDBOX_REVIEW1_FREEZE_VI.md) · [ETP 1.1](../../../docs/TOOLSANDBOX_ETP_1_1_VI.md) · [Đối soát](audit.json) · [Tổng hợp](summary.csv) · [Từng episode](episodes.csv) · [Lý do rà soát](screen.csv)

**Hoàn tất 657/657 episode trên cùng 73 ID test, seed 42.** Đây là đợt riêng, không trộn pilot hoặc kết quả cũ. Không có episode bị bỏ hay chạy lại. Có 13.591 phản hồi HTTP 200 với ID riêng, khớp nhật ký và sổ chi. Tổng OpenRouter 1,99148421722 USD trên trần 3 USD. Có 947 lượt simulator trong tổng này.

## Kết quả sơ bộ

Điểm trong bảng là `candidate` sau rà soát một lượt. Có 282 ca scorer yêu cầu đọc, cùng 4 ca đối chiếu thêm trong [phiếu](screen.csv). 371 ca còn lại dùng kết luận quy tắc. Cột `etp` chính thức trong CSV để trống cho tới khi đủ hai phiếu độc lập và phân xử bất đồng. Cần đưa [bằng chứng đã ẩn cấu hình](readers/evidence.jsonl) và [phiếu trống](readers/template.csv) cho mỗi người chấm, tách riêng khỏi kết quả dưới đây.

| Phương pháp | Router | Pass / 73 | Tỷ lệ | Native similarity | Token TB | Giây hữu ích TB | USD thực trả |
|---|---|---:|---:|---:|---:|---:|---:|
| Single | — | 45 | 61,64% | 0,7475 | 38.682 | 25,93 | 0,2513 |
| M2 | Jev 1.14 | 49 | 67,12% | 0,8115 | 44.830 | 21,71 | 0,1822 |
| M2 | Nemotron | 49 | 67,12% | 0,7795 | 47.883 | 25,32 | 0,1991 |
| M2 | Gemini Decisions | 54 | 73,97% | 0,8721 | 36.901 | 20,40 | 0,2501 |
| M2 | DeepSeek | 53 | 72,60% | 0,8719 | 37.886 | 27,07 | 0,1921 |
| M4 | Jev 1.14 | 56 | 76,71% | 0,8662 | 54.779 | 25,66 | 0,2187 |
| M4 | Nemotron | 52 | 71,23% | 0,7824 | 50.730 | 24,80 | 0,2112 |
| M4 | Gemini Decisions | **59** | **80,82%** | 0,8590 | 43.881 | 25,03 | 0,2993 |
| M4 | DeepSeek | 57 | 78,08% | **0,8749** | 38.218 | 26,42 | 0,1875 |

USD là tổng tiền OpenRouter của mỗi cấu hình, có cả simulator. Mỗi episode có ít nhất một cặp nhà cung cấp và mức dịch vụ chưa có trong bảng giá đóng băng, nên không báo USD chuẩn hóa. Số token và thời gian theo ledger v2, loại chi phí mô phỏng khỏi chỉ số tài nguyên hệ thống. Đợt này dùng 8 tiến trình đồng thời. Khi so sánh thời gian với đợt 6 tiến trình cũ cần tính đến tải dịch vụ.

## M4 so với M2 cùng router

| Router | Chỉ M4 đạt | Chỉ M2 đạt | Cùng kết quả | Chênh số đạt | Thay đổi theo nhóm hành động / tra cứu / thiếu thông tin |
|---|---:|---:|---:|---:|---|
| Jev | 9 | 2 | 62 | +7 | +2 / +3 / +2 |
| Nemotron | 4 | 1 | 68 | +3 | +2 / 0 / +1 |
| Gemini | 6 | 1 | 66 | +5 | +2 / 0 / +3 |
| DeepSeek | 7 | 3 | 63 | +4 | 0 / −1 / +5 |

M4 có tỷ lệ đạt sơ bộ cao hơn M2 với cả bốn router. Mức tăng của DeepSeek tập trung ở nhóm thiếu thông tin. Với Gemini, native similarity giảm từ 0,8721 xuống 0,8590 dù ETP tăng. Kết quả mô tả cả gói Progress và SR. Không suy ra tác động riêng của SR, của phần sửa reviewer hay ý nghĩa thống kê. Mỗi router gặp cùng 73 task, không xem bốn lượt trên mỗi task như các mẫu độc lập.

## Những điểm cần lưu ý khi chấm độc lập

- 325 episode dừng ở `stop_incomplete`. Trong đó 268 ca có bằng chứng đạt theo rà soát. Dùng toàn bộ nội dung đã gửi và hậu điều kiện, không suy từ trạng thái dừng.
- 8/794 lượt review trả object có `status` của expert thay vì `verdict`. Cả 8 episode dừng với `Invalid verdict`, đều trượt theo bằng chứng thực thi và được giữ nguyên. M2 có 3 Jev và 1 Gemini. M4 có 2 Jev và 2 DeepSeek.
- Một ca sửa lời nhắc trên đúng ID sau khi tạo và hai ca nhắn đúng nguyên văn user cung cấp dù có thêm “Hey” so với gold tĩnh được tính đạt sau khi đối chiếu. Một ca đã trả đúng nội dung tin nhắn trước khi hiểu nhầm câu tiếp theo cũng được giữ điểm.
- Với dự báo nhiều ngày, đối chiếu ngày 0 và ngày 1 theo tool. Với việc sắp tới, đối chiếu đồng hồ thực tế. Chín cấu hình đều liệt kê một mục đã quá hạn ở `search_reminder_with_recency_upcoming_implicit`. Chỉ trùng tên mục đúng chưa đủ.
- Tool tra địa chỉ trả cùng Plus Code cho cả chín cấu hình ở `find_address_with_lat_lon`. Theo tiêu chí địa chỉ đường phố cũ, cả chín ca trượt. Nếu chấp nhận Plus Code thì mỗi cấu hình cùng tăng 1/73, tương đương 1,37 điểm phần trăm, và các chênh lệch ghép cặp giữ nguyên. Tên trạm thời tiết có thể thay đổi nên cần đối chiếu vị trí truy vấn và giá trị thực tế.

## Tái kiểm tra offline

Từ thư mục routerlab với môi trường ToolSandbox của dự án, chạy các lệnh dưới đây. Lệnh đầu xác minh khóa. Chỉ chạy bước xuất điểm sơ bộ trong thư mục của đợt này trước khi nhập phiếu độc lập.

```powershell
python -B scripts/run_ts_review1.py
python -B scripts/score_ts_review1.py --screen reports/toolsandbox_sr_v21/test_review1/screen.csv
python -B scripts/ts_review1_packets.py
python -B scripts/audit_ts_review1_result.py
```

Các tệp có tiền tố `partial_` là ảnh chụp trong lúc chạy. Dùng các tệp không có tiền tố này cho toàn bộ 657 episode. Nhật ký gốc ở `runs/litemas_v2_1/ts_review1_test_s42`. Không ghi đè bảng báo cáo lịch sử.

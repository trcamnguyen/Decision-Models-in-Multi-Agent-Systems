# Kế hoạch chạy Jev-LiteMAS trên Train-100

Đã triển khai ba cấu hình trên cùng [tập validation](../../validation/apibank_train100/README.md). Các bảng dưới đây là **ước tính trước thí nghiệm**. Chưa có điểm số của các biến thể mới.

| Phương pháp | Tên khi chạy | Lượt nhiệm vụ | USD dự kiến |
|---|---|---:|---:|
| Jev-LiteMAS gốc | `jev` | 100 | 0,3926 |
| Thêm Progress Features | `jev_progress` | 100 | 0,4029 |
| Thêm Progress Features và Dynamic Action Masking | `jev_progress_mask` | 100 | 0,4029 |
| Tổng | `all` | 300 | 1,1984 |

Dự phòng 25% đưa ngân sách lên khoảng **1,50 USD**. Nếu giữ lại 0,16 USD, nên có khoảng **1,66 USD** trước khi chạy. Mức này không bảo đảm hoàn thành nếu phí hoặc số lượt gọi thực tế tăng mạnh.

## Giao thức

Cả ba cấu hình dùng Jev 1.14, Qwen3.5-9B và DeepSeek V4.1 Flash 1214. Mỗi nhiệm vụ có tối đa 10 hành động kể cả Finish, 6 lượt sinh mỗi hành động và 30 lượt sinh toàn nhiệm vụ kể cả reviewer. Các quyết định screen và next_action tính phí riêng. Giữ nguyên [workflow](../../src/routerlab/apibank/workflow.py), [ngân sách](../../src/routerlab/apibank/etp30.py), tiêu chí dừng và cách chấm. Mỗi cấu hình dùng một môi trường phát lại độc lập.

[Progress Features](../../src/routerlab/apibank/progress.py) bổ sung thông tin cho hai quyết định của Jev. Mô hình thấy tác giả, chuỗi lặp bản nháp và tác giả, số khóa thay đổi, lỗi cấu trúc, dấu hiệu từng thực thi thất bại khi lịch sử có đối số, số lượt review, số lần yêu cầu sửa trong bước hiện tại và ngân sách toàn nhiệm vụ còn lại. Tên đối số được so không phụ thuộc thứ tự, số được chuẩn hóa theo schema số. Giữ nguyên giá trị chuỗi và nội dung câu trả lời. Các đặc trưng chỉ dùng dữ liệu công khai của tác tử, không dùng nhãn, dữ liệu ẩn hay kết quả tương lai. Prompt expert và reviewer không nhận thêm trường progress. Thông tin hợp lệ chỉ là kiểm tra sơ bộ theo schema, không xác nhận thao tác đúng ý định.

Dynamic Action Masking chỉ thay đổi danh sách lựa chọn trong yêu cầu định tuyến. Khi hai bản nháp liền nhau cùng tác giả, tương đương và đều đã qua sàng lọc, tạm loại tác giả đó tại quyết định kế tiếp. Nếu có lỗi cấu trúc thì loại thêm STOP. Khi bản nháp hợp lệ, STOP vẫn là lựa chọn của Jev. Mỗi lần ra quyết định đều tính lại tập lựa chọn. Không ép dừng sớm và không thay đổi cơ chế chọn bản nháp khi hết ngân sách. Mask không phải bộ chặn thực thi khi không còn lượt định tuyến. Mọi lựa chọn ngoài tập cho phép gây lỗi được ghi nhận. Với hai cấu hình mới, trace có thêm `decisions` để đối chiếu đặc trưng, lựa chọn, mask và vị trí sự kiện.

## Phương pháp ước tính

[Script ước tính](../../scripts/estimate_apibank_dev100.py) kiểm tra SHA-256 của 242 trace Jev-LiteMAS cũ, tách lượt theo expert, reviewer, screening và routing. Điều chỉnh trọng số L1/L2/L3 thành 66/17/17. Dùng độ dài JSON và mật độ từ, dấu câu để hồi quy số token đầu vào riêng cho từng nhóm. Thay phần trạng thái nhiệm vụ cũ bằng kích thước quan sát khi phát lại lời giải của validation ở vị trí tương đối tương ứng. Phần lịch sử draft, số lượt gọi và token đầu ra được ước tính theo các trace cũ. Phí biên đầu vào được suy ra từ phí đã ghi nhận theo loại yêu cầu.

Ước tính mỗi phương pháp dùng khoảng 1.270 lượt expert, 35 lượt review và 2.366 quyết định. Các đặc trưng mới tăng khoảng 246 nghìn token gửi Jev cho 100 nhiệm vụ, tương đương khoảng 0,0103 USD. Dự toán chưa trừ chi phí do giảm số lựa chọn hay giảm số lần gọi nhờ masking. Nếu riêng biến thể cuối giảm 20% chi phí, tổng còn khoảng 1,118 USD. Đây là kịch bản giả định. Biến động nhà cung cấp, truy vấn tìm công cụ, độ dài câu trả lời, lần thử lại và tỷ lệ chuyển reviewer có thể thay đổi chi phí. [Chi tiết từng thành phần](train100_cost.json).

## Kiểm thử và thực nghiệm

Từ thư mục `routerlab`, trong môi trường API-Bank, các lệnh sau chỉ kiểm tra cục bộ.

```powershell
$env:PYTHONPATH = "$(Resolve-Path src);$(Resolve-Path scripts)"
python scripts/run_apibank_dev100.py
python -m pytest -q tests/test_apibank_progress.py tests/test_apibank_dev100.py
python scripts/estimate_apibank_dev100.py
```

Lệnh ước tính cần kho trace lịch sử cục bộ. [Runner](../../scripts/run_apibank_dev100.py) chỉ gửi yêu cầu khi bật `--run` và cung cấp `--max-usd`. Mặc định chọn cả ba phương pháp. Một ngưỡng chi chung áp dụng cho cả đợt, kể cả khi tiếp tục. Thứ tự ba phương pháp xoay vòng theo mã nhiệm vụ. Dữ liệu nằm riêng trong `runs/apibank/dev100_progress_v1`, gồm sổ chi phí, cấu hình đã khóa, trace, mã băm và tổng hợp từng phương pháp. Chạy một tiến trình tại một thời điểm. Không sửa cấu hình giữa chừng hoặc trộn nhiều đợt vào một thư mục.

Đánh giá bao phủ lời gọi tham chiếu, số lượt sinh, quyết định, review, số lần hết lượt, tỷ lệ lặp, phí thực tế và những cặp đổi kết quả. Đọc lại các trường hợp mất bao phủ và hành động ghi lặp. Điểm bao phủ của môi trường phát lại chỉ dùng để chọn phương pháp thử nghiệm tiếp theo, không thay thế End Task Pass trên tập 242.

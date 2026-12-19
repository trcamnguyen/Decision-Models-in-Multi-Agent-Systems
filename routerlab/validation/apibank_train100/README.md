# API-Bank Train-100 · Tập phát triển cho điều phối

[Xem ba cấu hình đã triển khai, dự toán và hướng dẫn kiểm tra ngoại tuyến](../../reports/apibank/TRAIN100_PROGRESS_VI.md).

Tập validation tự xây dựng từ [ba tệp huấn luyện API-Bank](https://huggingface.co/datasets/liminghao1630/API-Bank/tree/12e8158b7628c168f07e8f31fbbe3445e99f44cf/training-data) của Li và cộng sự, [EMNLP 2023](https://arxiv.org/abs/2304.08244). Bộ tác giả tách dữ liệu train và test. 100 nhiệm vụ ở đây là lựa chọn của nghiên cứu.

| Cấp | Nhiệm vụ | 1 lời gọi | 2 lời gọi | 3 lời gọi |
|---|---:|---:|---:|---:|
| L1 | 66 | 40 | 21 | 5 |
| L2 | 17 | 8 | 9 | 0 |
| L3 | 17 | 7 | 10 | 0 |
| Tổng | 100 | 55 | 40 | 5 |

Các cột đếm API nghiệp vụ, chưa gồm 53 lượt tìm công cụ và bước trả lời. Tỷ lệ cấp độ xấp xỉ 161/41/40 trên 242 nhiệm vụ test. Dữ liệu train thiên về y tế và bảo hiểm mô phỏng. Mọi nội dung nghiệp vụ chỉ phục vụ thử nghiệm.

## Chọn mẫu và tách dữ liệu

1. Chọn dòng dự đoán câu trả lời có lịch sử gọi công cụ. Một dòng có thể là một đoạn hội thoại đến thời điểm đó. Giữ riêng các phát biểu User và kiểm tra yêu cầu cùng những lời gọi đã ghi. Bỏ các dòng chỉ dự đoán lệnh API, dòng không phân tích được, dữ liệu thiếu kết quả và trường hợp tham số không có căn cứ rõ trong yêu cầu hay kết quả trước. Lọc tiếng Anh ASCII, tối đa ba lượt người dùng và ba lời gọi nghiệp vụ, tránh các tham số phức tạp hoặc lặp cùng API. Có thiên lệch về yêu cầu ngắn, dễ phát lại.
2. Chọn có chủ đích theo cấp, nội dung và khả năng phát lại, giữ cả mẫu một thao tác lẫn nhiều thao tác. Mã dòng đã chốt trong [script tạo tập](../../scripts/build_apibank_dev100.py). Các chỉ số bắt đầu từ 0. Phiên bản và mã băm lưu ở [manifest](manifest.json). Không sử dụng kết quả của các biến thể mới để tuyển mẫu.
3. Chuẩn hóa chữ thường, dấu câu, khoảng trắng và thay chuỗi số bằng ký hiệu chung. Không có yêu cầu đầy đủ hay phát biểu đầu tiên trùng theo phép chuẩn hóa trong 100 mẫu hoặc với 242 mẫu test. So sánh 24.200 cặp bằng Jaccard trên tập chuỗi ba ký tự của yêu cầu đầy đủ, giá trị cao nhất 0,3525. Phép kiểm tra này không loại trừ các yêu cầu diễn đạt khác nhưng cùng ý nghĩa.
4. [tasks.jsonl](tasks.jsonl) chứa đầu vào. Chỉ chuyển `initial.user` và `initial.tools` cùng trạng thái thực thi công khai vào mô hình. [index.csv](index.csv) dùng truy xuất nguồn và thống kê. [catalog.json](catalog.json) chứa danh mục tìm kiếm. [fixtures.json](fixtures.json) chứa tham số, phụ thuộc và kết quả đã ghi. Không gửi ba tệp sau vào prompt. Không dùng câu trả lời tham chiếu để dẫn đường.

## Môi trường phát lại

Các API nghiệp vụ được chọn không có triển khai cùng tên trong bộ công cụ test cục bộ. [Adapter](../../scripts/apibank_dev100.py) trả quan sát ghi sẵn nếu tên, khóa, giá trị và phụ thuộc phù hợp. So sánh số theo giá trị, chuỗi không phân biệt hoa thường và chuẩn hóa khoảng trắng. Cho phép đổi thứ tự thao tác độc lập. L1 giữ mô tả công cụ của mẫu. L2 và L3 mở đầu bằng ToolSearcher. Tìm tối đa năm công cụ có từ khóa khớp trong danh mục chung của cấp, xếp theo tên và mô tả. Đã tăng số kết quả từ ba lên năm trong kiểm tra khả năng truy xuất bằng truy vấn tham chiếu. Cơ chế này khác MiniLM của tập test.

Thiếu bản ghi trả về lỗi chung. Không kết luận mọi phương án thiếu bản ghi là sai. Chưa mô phỏng chuyển trạng thái cơ sở dữ liệu tùy ý, chưa thẩm định ngữ nghĩa độc lập và không có điểm ETP tự động. Câu trả lời có thể sai dù đã gọi đủ công cụ. Nếu phát hiện hạn chế của fixture khi so sánh, đánh dấu và xét cùng một trường hợp trên cả hai phương pháp, không loại riêng theo kết quả.

## Cách sử dụng

Trong thư mục `routerlab` với môi trường API-Bank đã cài, chỉ cần các tệp trong thư mục này để kiểm tra ngoại tuyến.

```powershell
$env:PYTHONPATH = "$(Resolve-Path src);$(Resolve-Path scripts)"
python scripts/apibank_dev100.py
python -m pytest -q tests/test_apibank_dev100.py
```

Để tạo lại dữ liệu từ nguồn, tải `lv1-train.json`, `lv2-train.json`, `lv3-train.json` từ liên kết đầu trang vào `runs/apibank/training-data`, giữ nguyên phiên bản upstream test, chạy `python scripts/build_apibank_dev100.py`. Một lần chạy mới với backend do người nghiên cứu cấu hình có dạng sau.

```python
from apibank_dev100 import load, run

def evaluate_one(uid, backend):
    tasks, banks, fixtures = load()
    task = tasks[uid]
    return run(task, banks.get(str(task["level"]), {}), fixtures[uid], backend, mode="jev")
```

Dùng backend mới cho mỗi nhiệm vụ. Chạy tuần tự trong tiến trình riêng vì adapter thay lớp môi trường trong phạm vi một lần gọi. Giữ cùng mô hình, nhiệt độ và giới hạn cho các biến thể. Mã kiểm tra sử dụng backend dựng sẵn, không có suy luận trả phí. Kết quả 100/100 chỉ xác minh đường đi tham chiếu. Cột `reference_covered` cho biết tất cả API nghiệp vụ tham chiếu có lượt khớp, `finish` ghi nhận câu trả lời, `unmatched` đếm lỗi và `repeat_success` đếm lần gọi nghiệp vụ thành công bị lặp. Dùng [đề xuất cải tiến](../../docs/APIBANK_JEV_IMPROVEMENT_VI.md) để chọn tiêu chí thử nghiệm.

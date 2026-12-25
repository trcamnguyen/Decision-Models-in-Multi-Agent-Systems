# SkillOrchestra · Đối chiếu API-Bank và ToolSandbox

**Khuyến nghị dùng 167/242 (69,01%) làm kết quả ETP sơ bộ của baseline API-Bank đã chạy, ghi rõ phiên bản.** Đợt này chỉ kiểm định ngoại tuyến. Không chạy lại hoặc cộng điểm cho các hành động chưa được thực thi. Kết quả trên ToolSandbox là 39/73 sau sửa, với hai thành phần dự phòng chưa có trong lần chạy API-Bank. Đây là đối chứng điều phối bằng LLM tổng quát, không dùng decision model chuyên biệt.

[Báo cáo RQ2](README.md) · [Kết quả phát lại](skill_audit.json) · [17 quyết định dừng sớm](fallback.csv) · [Thiết kế ToolSandbox](../skill_paper_s42/PROTOCOL_VI.md) · [Script kiểm định](../../scripts/audit_skill_bank_parity.py)

## Mức tương đương

| Thành phần | Kết quả đối chiếu |
|---|---|
| Backbone | Hai bên dùng DeepSeek V4.1 Flash 1214 cho học và điều phối, Qwen3.5-9B cho worker. Không dùng reviewer LiteMAS, Progress hoặc SR. |
| Xếp hạng | Cùng hàm chọn worker theo trung bình hậu nghiệm Beta có trọng số trừ 0,1 lần USD trung bình. Khi trọng số hợp lệ, phát lại khớp cả worker, trọng số và điểm số ở 192/192 lượt validation, 729/729 lượt ETP và 433/433 lượt Strict đã giao việc. Đây là kiểm tra quyết định đã nhận, không chứng minh cùng kết quả nếu thay prompt. |
| Quyền tool | ToolSandbox có sáu vai trò với tập tool khác nhau. API-Bank cho hai worker của mỗi mode thấy cùng danh mục công khai. Hợp đồng giới hạn search theo ToolSearcher, verify theo ngân sách và buộc answer ở hành động cuối. Không mang bộ lọc theo tool đầu tiên hay clarify của ToolSandbox sang API-Bank. |
| Exploration | API-Bank có 80 task fit và 20 validation không giao nhau. Phân chia nội bộ 56/24 của pipeline khác validation chọn handbook. Mỗi nhánh thay worker trên cùng tiền tố. Có 4 cặp khác kết quả ở search, 7 act, 2 verify, 1 answer. ToolSandbox có 43/13 và dùng thêm ví dụ đơn khi thiếu cặp. |
| Gộp skill | Đối chiếu 50 sự kiện học đầu và 105 sự kiện tiếp tục. Cả 8 đề xuất gộp đều bị từ chối. Không có skill bị mất do trùng ID trong lần học này. Nếu huấn luyện mới cần bảo vệ ID ở bước gộp. Không sửa checkout gốc. |
| Chọn handbook | Các bản 15, 26 và 39 kỹ năng lần lượt đạt 15, 15 và 14 trên 20 theo chỉ báo bao phủ lời gọi tham chiếu và Finish. Bản 15 kỹ năng rẻ hơn khi đồng hạng. Đây là proxy phát triển, khác ETP validation của ToolSandbox. Không lấy test để đổi handbook. |
| Dự phòng | API-Bank yêu cầu trọng số dương, chưa yêu cầu LLM đề xuất worker. ToolSandbox có bước lọc trọng số và đề xuất dự phòng. Phát lại bằng phân bố đều trong mode khi thiếu cả hai cho phép chọn worker ở 3 ETP và 14 Strict. Không có đầu ra của worker ở các lượt này. |

Trong 729 lượt ETP thực sự giao việc, 449 lượt hòa điểm năng lực và cũng là 449 lượt chọn worker rẻ hơn. Cả hai vai trò được xét trên quyền như nhau trong một mode. Không quy toàn bộ kết quả cho việc học năng lực. Trên ToolSandbox, nhiều bước chỉ có một worker phù hợp theo quyền.

## Phạm vi có thể dùng

- **ETP** có 227 lần gửi phản hồi, 11 lần dừng lặp, 3 lần dừng do trọng số và 1 lần chạm trần. Ba task L1-041, L1-232, L3-119 có trọng số bằng 0. Nếu chỉ thay cơ chế xử lý trọng số ở đúng ba điểm này, cố định các phản hồi trước đó và mọi task khác, ngay cả khi cứu được cả ba thì tối đa 170/242 (70,25%). Đây là cận giả định, không áp dụng khi thay prompt hoặc học lại. Kết quả gốc còn 129 trường hợp qua rà soát AI và chờ thẩm định độc lập. Phí đã biết 0,064182 USD, thiếu giá của hai HTTP 502. Chín episode được tiếp tục từ tiền tố đã lưu trong đợt cũ. Không suy diễn phí toàn tập từ giá chuẩn hóa của 235/242 task.
- **Strict** có 51/447 điểm đúng theo đầu ra thô. Trong 373 lỗi định dạng, 14 xảy ra trước khi giao việc và 359 sau khi worker đã trả kết quả. [Phân tích cũ](../../runs/apibank/skillorchestra_ds_80_v1/format_diagnostic/summary.json) ghi 357 lời gọi thiếu ngoặc vuông, trong đó 213 qua checker khi thêm ngoặc. Prompt worker đã chỉ định ngoặc vuông. Việc tự bọc ngoặc sẽ thay điều kiện chấm. Giữ 264/447 dưới dạng kiểm tra độ nhạy, không thay 51/447. Strict của baseline này nằm ngoài ma trận RQ2.
- **Quyết định sử dụng** giữ baseline theo hệ thống với chú thích khác biệt. Nếu muốn tuyên bố cùng phiên bản policy trên cả hai benchmark, cần khóa prompt có đề xuất worker, tích hợp kiểm tra gộp an toàn, chọn lại trên validation và chạy lại đủ ETP. Không chọn riêng ba task lỗi để thay điểm. Hạn mức M1 ToolSandbox không được dùng cho API-Bank.

Nguồn gốc nằm tại [tóm tắt 242](../../runs/apibank/skillorchestra_ds_80_v1/run_summary_242.json), [bảng ETP](../../runs/apibank/skillorchestra_ds_80_v1/etp_results/episodes.csv) và [bảng Strict](../../runs/apibank/skillorchestra_ds_80_v1/strict_results/points.csv). Script xác minh mã băm nguồn đã khai báo, sổ học, lựa chọn, báo cáo và trace. Các nhãn cũ vẫn có tính sơ bộ. Không đánh đồng đối chiếu mã băm với chấm độc lập.

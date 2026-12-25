# LiteMAS · Hướng dẫn hiện hành cho nhóm khóa luận

> **Mốc chấm AI seed 42.** [Báo cáo ba câu hỏi nghiên cứu](../reports/thesis_ai_s42/README.md) · [Ma trận 48/48](../reports/thesis_ai_s42/matrix.csv) · [Kiểm định ETP](../reports/thesis_ai_s42/AUDIT_VI.md). Đã thẩm định bằng AI 4.840 hồ sơ API-Bank và 1.387 hồ sơ ToolSandbox. Giữ riêng 9 ô Strict và 2 đối chứng Strict bổ sung. Bốn ô API-Bank có điều kiện chạy lịch sử. Không sử dụng nhãn sơ bộ của các mốc dưới đây để thay kết quả mới.

[Mốc RQ2 cũ](../reports/rq2_s42/README.md) · [CSV hiện hành](../reports/thesis_ai_s42/matrix.csv) · [API-Bank trước bổ sung baseline](../reports/apibank/RESULTS_V2.md) · [ToolSandbox ts-review-1](../reports/toolsandbox_sr_v21/test_review1/README.md) · [Định nghĩa SR](LITEMAS_V2_1_SR_VI.md)

## Câu hỏi nghiên cứu và phạm vi

Mục tiêu chính là so sánh các decision model đã huấn luyện sẵn trong điều phối động hệ đa tác tử dùng SLM. Hai benchmark hiện hành là API-Bank và ToolSandbox. Bản này cập nhật tiến độ và ngoại lệ so với [thiết kế v2 gốc](LITEMAS_V2_HANDOFF_VI.md). Các tài liệu v1 và v2 đã được khóa vẫn mô tả đúng phiên bản tại thời điểm lập.

| Câu hỏi | Đối chiếu phù hợp | Giới hạn hiện tại |
|---|---|---|
| RQ1. Điều phối động so với các baseline | Cùng tập task, trình bày Single, Fixed, Random, Magentic-One, SkillOrchestra và các phương pháp động | ToolSandbox đã cập nhật hội thoại cho Fixed và Random. Hai baseline LLM có giao thức riêng. |
| RQ2. Decision model nào phù hợp hơn | So Jev 1.14, Nemotron, Gemini Decisions và DeepSeek trong từng workflow. Báo kết quả, chi phí, thời gian, token và phân nhóm task | ToolSandbox đủ bốn router ở M1, M2 và M4. M3 có Jev và Nemotron. Thiếu USD chuẩn hóa và thời gian đầy đủ của M3. |
| RQ3. Progress và SR đem lại gì | Đối chiếu M2 → M3 → M4 trên Jev và Nemotron ở cả hai benchmark. | Với Gemini và DeepSeek chỉ kết luận về thay đổi gộp M2 → M4. |

## Phần dùng chung và phần riêng

- M1 chỉ điều phối. M2 dùng routing, screening và reviewer khi được yêu cầu. M3 thêm Progress cho decision model. M4 thêm SR sau REVISE. Cùng expert sửa đề xuất chưa thực thi theo feedback, adapter kiểm tra và đưa kết quả về quy trình screening.
- API-Bank giữ ETP 242 và Strict 447 riêng. A1 dùng expert LLM với Jev để đối chiếu M2 dùng SLM. Prompt, scorer, giới hạn và bảng kết quả API-Bank giữ nguyên.
- ToolSandbox dùng [ts-review-1](TOOLSANDBOX_REVIEW1_FREEZE_VI.md), [ETP 1.1](TOOLSANDBOX_ETP_1_1_VI.md) và giới hạn 12/16/7/600 giây. Chỉ reviewer của M2, M3 và M4 có ba câu bổ sung. Không chèn reviewer hoặc SR vào Single, Fixed, Random hay M1. Hai hệ native giữ orchestrator và giao thức riêng. Cần công bố khác biệt về cơ chế hội thoại và mô hình điều phối khi so toàn hệ thống.
- Điểm tự chủ dựa trên bằng chứng thực thi và nội dung đã gửi. Native similarity báo riêng. Giữ chi phí thực trả gồm simulator và chỉ số tài nguyên v2 ở các cột riêng. Để trống giá chuẩn hóa khi thiếu giá phù hợp. Ưu tiên so theo cặp cùng ID và cùng điều kiện. Một task chạy với nhiều router vẫn là một task khi đo độ bất định.

## Bàn giao

1. Xác minh [khóa ToolSandbox](../configs/litemas/toolsandbox.review1.release.json) theo hướng dẫn đóng băng. Bản này lưu mốc sau 657 episode, không thay khóa trước inference.
2. Dùng [phiếu và lý do đã phân xử](../reports/ts_complete_s42/audit.csv) để truy vết. Nếu tổ chức chấm bằng người thật, tạo mã mới và giấu toàn bộ nhãn AI. Xem thêm [phiếu API-Bank](../reports/thesis_ai_s42/bank_audit.csv). Ưu tiên kiểm tra QueryAgenda, SearchEngine và 17 ca địa chỉ trả về mã vị trí.
3. M1 Jev và Gemini đã hoạt động trở lại. [Sáu ô bổ sung](../reports/ts_complete_s42/ledger.csv) hoàn tất, bao gồm Fixed, Random, M3 Jev và M3 Nemotron. Giữ riêng phí học handbook, phí của lượt lỗi và phí dùng để so sánh.
4. Dùng [ma trận hiện hành](../reports/thesis_ai_s42/matrix.csv) cho báo cáo tiến độ. Tài liệu v1 ba benchmark và bản kiểm kê v2 offline là các mốc lịch sử.

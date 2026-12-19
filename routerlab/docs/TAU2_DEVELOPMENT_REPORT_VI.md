# Phát triển τ²-Bench trong RouterLab

> Tài liệu theo giai đoạn. Xem [kiến trúc chung Jev-LiteMAS](TAU2_DECISION_MODELS_VI.md) và [kết quả Global200](TAU2_GLOBAL200_RESULTS_VI.md) để biết quyết định hiện tại.

**Tổng kết đến 18/12/2026** · [Hướng dẫn kiểm tra](TAU2_REPRODUCTION_VI.md) · [Dữ liệu theo task](../reports/tau2/pilot54.csv) · [Danh mục bằng chứng](../reports/tau2/README.md)

## Kết luận nghiên cứu

**Giữ Global Single Dual làm baseline, giữ V3.1 làm đối chứng cho định tuyến theo miền và chưa mở rộng thí nghiệm.** Trên cùng 54 task, V3.1 đạt 43 so với 40 của Single. Chỉ có 9 cặp khác điểm, trong đó V3.1 thắng 6 và thua 3. V3.1 sử dụng một Executor duy nhất trong mỗi task. Chưa thể quy ba điểm tăng thêm cho việc nhiều chuyên gia kết hợp kết quả của nhau.

Jev-LiteMAS Core cho thấy một lợi ích cụ thể. Số task gặp lỗi công cụ phía agent giảm từ 20 xuống 9. Tuy nhiên, Core hoàn thành 37 task và cả bốn task mà Core thắng Single đều không gọi Reviewer. Có hai vấn đề khác nhau cần giải quyết trước khi đầu tư thêm vào phản biện. Expert thường lặp đề xuất ngay cả khi đã nhận phản hồi. Sau khi hủy nháp, harness còn làm mất phản hồi khi router chọn lại expert.

## 1. Từ Telecom đến bài toán ba miền

Câu hỏi ban đầu là liệu một decision model có thể chọn chuyên gia SLM và thời điểm STOP tốt hơn một agent có quyền truy cập toàn bộ công cụ. Với Telecom, caller có thể thao tác trên thiết bị. Một lỗi từ caller có thể làm task trượt ngay cả khi phía dịch vụ chọn đúng hành động.

| Telecom Pilot24, mỗi ô là số task đạt trên 24 | Single | Fixed | JEV |
|---|---:|---:|---:|
| [Qwen3.5-9B cho cả worker và caller](TELECOM_PILOT24_RESULTS_VI.md) | 7 | 3 | 12 |
| [Worker 9B trên Modal, caller DeepSeek Flash](../reports/tau2/modal_flash_pilot24.md) | 6 | 2 | 3 |
| [Dùng cấu hình giao tiếp native](../reports/tau2/modal_native_pilot24.md) | 18 | 9 | 19 |
| [Cố định caller qua Together](../reports/tau2/modal_together_pilot24.md) | 24 | 14 | 22 |

Trong đợt Flash đầu tiên, 50/72 episode kết thúc bằng `user_error`. Harness sau đó đặt `enforce_communication_protocol=False` và ở đợt tiếp theo cố định provider. Các đợt khác nhau về điều kiện phục vụ và hội thoại. Chênh lệch giữa các hàng không đo riêng tác động của router. Lỗi caller có điểm vẫn được giữ trong mẫu.

[Official50 Telecom](../reports/tau2/telecom_official50.csv) gồm chính 24 task trên và 26 task bổ sung. Trên 26 task bổ sung, Single đạt 26 và JEV đạt 24. Cộng hai phần cho kết quả **50/50 và 46/50**. Không có 74 quan sát độc lập. [Main300](../manifests/telecom_text_main300_s42.json) là danh sách dự kiến gồm Official50, 64 task còn lại của base 114 và 186 task bổ sung từ full. Chưa có kết quả thí nghiệm 300 task trong báo cáo này.

Để kiểm tra hiệu ứng trần, nhóm chạy [Native Single](../reports/tau2/native_single.md) và [so sánh backbone](../reports/tau2/slm.md). Qwen3.5-9B đạt 24/24, Qwen3.5-2B đạt 21/24, Ministral 3 8B đạt 10/24 và Gemma 4 E4B với cấu hình min1 đạt 4/24. Giữ worker Qwen 2B và [đổi caller](../reports/tau2/callers.md) từ DeepSeek qua Together sang GPT-4.1 cho kết quả 21 và 23. Đây là số đo trên cùng tập nhỏ. Chúng không dự đoán được điểm toàn benchmark.

## 2. Cách so sánh trên Global Pilot54

- Dùng [τ²-Bench tại revision đã khóa](https://github.com/sierra-research/tau2-bench/tree/ac0d50e8897c12788a52b16cf57cc1d148715637), tiếng Anh, text, seed 42, một trial mỗi ID. [Airline 15](../manifests/airline_text_pilot15_s42.json), [Retail 15](../manifests/retail_text_pilot15_s42.json) và [Telecom 24](../manifests/telecom_text_v1_pilot24_s42.json) là một tập phát triển tự chọn. Điểm tổng là số task đạt, nên Telecom chiếm 24/54 trọng số.
- Single nhìn thấy policy và công cụ của ba miền. Router và agent không nhận nhãn miền thật, đáp án hoặc trạng thái riêng của evaluator. Hệ thống dùng miền thật để khởi tạo simulator và chấm. [Baseline đã khóa](../manifests/tau2_global_single_dual_frozen_s42.json) được dùng lại xuyên suốt.
- Worker Qwen3.5-2B trên Modal, tắt thinking, nhiệt độ 0, tối đa 512 token mỗi phản hồi. Caller DeepSeek V4.1 Flash 1214 qua Together. Mỗi episode có giới hạn 150 bước, 10 lỗi và 900 giây. Giữ evaluator native cho Dual. Chỉ Telecom cấp công cụ cho caller. Airline và Retail có hội thoại với khách.
- [Ba chế độ Single](../reports/tau2/single.md) cho kết quả Dual 40/54, No-User bắt buộc gọi tool 1/54, No-User tự chọn 22/54. Với Airline và Retail, No-User dùng ticket chuyển đổi riêng. Vì đầu vào và điều kiện kết thúc khác nhau, chênh lệch này không đo riêng hiệu quả của caller. Chọn Dual làm chuẩn cho các vòng sau.

## 3. Kết quả ghép cặp theo task

Thắng là MAS đạt trong khi Single trượt. Thua là trường hợp ngược lại. Cột cuối là p hai phía của kiểm định McNemar chính xác trên các cặp khác điểm, chưa hiệu chỉnh nhiều so sánh.

| Cấu hình | Airline /15 | Retail /15 | Telecom /24 | Tổng /54 | Tỷ lệ | Thắng | Thua | p |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| [Single Dual](../reports/tau2/single.md) | 8 | 9 | 23 | 40 | 74,1% | — | — | — |
| [V1](../reports/tau2/v1.md) | 11 | 11 | 17 | 39 | 72,2% | 9 | 10 | 1,000 |
| [V2 Shared](../reports/tau2/v2.md) | 8 | 7 | 19 | 34 | 63,0% | 5 | 11 | 0,210 |
| [V3](../reports/tau2/v3.md) | 10 | 10 | 21 | 41 | 75,9% | 6 | 5 | 1,000 |
| [V3.1](TAU2_GLOBAL_MAS_V31_V32_RESULTS_VI.md) | 10 | 9 | 24 | **43** | **79,6%** | 6 | 3 | 0,508 |
| [V3.2](TAU2_GLOBAL_MAS_V31_V32_RESULTS_VI.md) | 9 | 8 | 23 | 40 | 74,1% | 6 | 6 | 1,000 |
| [Jev-LiteMAS Core](TAU2_JEV_LITEMAS_RESULTS_VI.md) | 8 | 9 | 20 | 37 | 68,5% | 4 | 7 | 0,549 |

Mỗi dòng dùng cùng ID, nhưng hành động có thể làm caller sinh hội thoại khác. Các thiết kế sau đã xem kết quả của các vòng trước. Không có cấu hình nào cho thấy cải thiện rõ về tỷ lệ hoàn thành so với Single trên Pilot54. Một trial chưa đo được độ ổn định giữa các lần chạy.

## 4. Chuyên gia đã dùng được công việc của nhau đến đâu?

| Vòng | Cơ chế và quan sát | Quyết định |
|---|---|---|
| V1 | JEV chọn specialist có tập công cụ hẹp. Airline và Retail tăng tổng cộng 5 task, Telecom mất 6. | Báo cáo theo miền để tránh che khuất đánh đổi. |
| V2 | Chia sẻ bằng chứng từ kết quả tool. Trên [12 task cần nhiều bộ quyền](../reports/tau2/v2_controls.csv), Shared có 15 lượt tra cứu lặp, Local 74 và Union 8. Số task đạt lần lượt là 7, 8 và 8. | Có dấu hiệu tái sử dụng dữ liệu. Giảm tra cứu lặp chưa chuyển thành nhiều task đạt hơn. |
| V3 | Analyst và Reviewer tạo 117 phản hồi nội bộ, trong đó 95 hợp lệ. Không ghi chú nào đến được Executor. | Chưa thể đánh giá khả năng sử dụng phản biện của Executor từ vòng này. |
| V3.1 | Đổi đồng thời sang Mammoth-1 và thay cách trình bày trạng thái. Router vẫn chọn tại mỗi bước nhưng giữ cùng Executor trong từng task. | Giữ làm đối chứng. Chưa tách được tác dụng của model, đầu vào router và giới hạn công cụ. |
| V3.2 | Trì hoãn thao tác ghi để router có thể yêu cầu review. Cả 55 nháp đều được thực thi nguyên trạng, gồm 2 nháp qua Reviewer. | Chưa có bằng chứng việc thêm điểm ra quyết định giúp sửa lệnh. |
| Core | JEV chọn một trong ba expert miền hoặc STOP và sàng lọc nháp ghi. LLM Reviewer đánh giá riêng. Cùng expert nhận yêu cầu sửa. Mỗi task thực tế chỉ dùng một expert miền. | Đo đường truyền phản hồi và hành động tiếp theo trước khi mở rộng pool. |

## 5. Lợi ích vận hành và chi phí

Tính thống nhất từ [bảng ghép cặp](../reports/tau2/pilot54.csv) của đợt kiểm tra Core. Chỉ đếm kết quả tool có requestor là assistant. Một số báo cáo giai đoạn dùng cả tool của caller hoặc cộng phí trên nhiều chế độ, nên không dùng lẫn các tổng đó với bảng này.

| Chỉ số trên 54 task | Single | V3.1 | V3.2 | Core |
|---|---:|---:|---:|---:|
| Lỗi / lượt gọi tool của agent | 61/426 | 14/393 | 20/404 | 18/452 |
| Task có ít nhất một lỗi tool của agent | 20 | 11 | 13 | 9 |
| Task đạt và không có lỗi tool của agent | 29 | 36 | 31 | 33 |
| Task chạm trần bước | 0 | 0 | 0 | 4 |
| Triệu token phía dịch vụ | 19,565 | 10,128 | 10,793 | 17,536 |
| USD API theo trace đã chấm, chưa gồm GPU | 0,1936 | 0,3447 | 0,3835 | 0,4327 |

Core giúp 14 task chuyển sang không lỗi tool và làm 3 task phát sinh lỗi, p = 0,0127 cho chỉ số phụ thăm dò này. Một task vẫn có thể thất bại khi không gọi sai tool, chẳng hạn dừng sớm hoặc thiếu bước xác nhận. V3.1 có nhiều task đạt không lỗi nhất.

Token phía dịch vụ gồm worker, router, sàng lọc và review. Core giảm 46,05% token worker so với Single nhưng chỉ giảm 10,37% khi cộng phần điều phối. Phí API gồm cả caller và evaluator, chưa phản ánh GPU của Qwen, các lần thử lỗi ngoài trace hay phép đo bổ sung. Không đủ dữ liệu để kết luận tổng chi phí giảm.

## 6. Jev-LiteMAS và điểm nghẽn phản hồi

Từ [252 bản nháp](../reports/tau2/drafts.csv), JEV cho qua 41 và chuyển 211 sang review. Có 210 lượt được review, gồm 10 ACCEPT và 200 REVISE. Trong 200 yêu cầu sửa, 139 lượt được trả trực tiếp, 60 lượt bị hủy khi hết lượt sửa và một lượt dừng khi đang chờ. Một nháp khác dừng trước review.

- **Khi đã nhận phản hồi**, 126/139 lượt sửa lặp nguyên lệnh và đối số, 12 lượt chuyển sang hỏi và 1 lượt đọc. Không có lệnh ghi khác ngay ở lượt kế tiếp. Chỉ giữ lần sửa đầu cho mỗi tổ hợp task, vị trí lịch sử và đề xuất thì còn 11/18 lượt lặp. Các vòng lặp dài làm tỷ lệ gộp tăng mạnh.
- **Sau khi hủy**, 59/60 trường hợp còn bước tiếp. Cả 59 đều dùng lại cùng expert, cùng lịch sử công khai, thiếu phản hồi trong đầu vào expert và sinh lại cùng đề xuất. Đây là vấn đề truyền thông tin xác nhận được từ trace và [mã Core](../src/routerlab/tau2_jev_litemas.py).
- **Chất lượng phản hồi** cũng cần được phân biệt với mức tuân thủ. Khi [kiểm tra riêng 55 nháp V3.2](../reports/tau2/probe55.csv), JEV chuyển 15 nháp, trong đó có 2/3 lỗi tool quan sát được. Reviewer độc lập yêu cầu sửa cả ba, nhưng có trường hợp viện dẫn sai số tiền. Không nên ép expert tuân theo mọi phản hồi.
- **Airline 041** cho thấy giới hạn của diễn giải điểm. Trong [kiểm tra thứ tự](../reports/tau2/order_check.json), đảo thứ tự thao tác đã khôi phục khớp cơ sở dữ liệu. Điểm gốc vẫn là 0. Phép phát lại chỉ giúp chẩn đoán.

Trong đợt Core, hai episode Telecom 016 và 019 được phục hồi sau lỗi giới hạn dịch vụ khi chưa có điểm. Retail 003 được chấm lại từ hội thoại đã lưu sau lỗi API. [Tổng hợp](../reports/tau2/summary.json) ghi 75 lượt thử lại ở tầng truyền tải. Kết quả cuối cùng đủ 54 ID. Các lượt thử lại không phải trial bổ sung.

## 7. Bước tiếp theo và giới hạn công bố

Ưu tiên duy nhất hiện tại là [kế hoạch giữ phản hồi khi quay lại expert](TAU2_JEV_LITEMAS_FEEDBACK_PLAN_VI.md). Giữ backbone và quyền chọn vai, STOP của router. Khi cùng expert quay lại cùng lịch sử sau khi hủy, chuyển tiếp phản hồi liên quan. Dùng các số đo ở mục 6 làm mốc. **Đây là kế hoạch chưa được thử nghiệm.** Tạm hoãn thay backbone và định tuyến sang expert sửa lỗi khác.

Các bảng công khai đủ để tính lại thống kê đã nêu từ dữ liệu rút gọn. Bản công khai lược bỏ hội thoại thô, thông tin triển khai cá nhân, đối số tool và file môi trường. Việc tái chấm toàn bộ trace gốc cần kho lưu nội bộ. Các runner trong nhánh phục vụ nghiên cứu tiếp theo, không bảo đảm tái tạo từng token của các dịch vụ từ xa.

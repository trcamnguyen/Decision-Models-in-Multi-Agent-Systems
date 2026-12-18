# Native Single · Ba backbone SLM trên Telecom Pilot24

> Bản lưu theo giai đoạn. Các đường dẫn trace nội bộ đã lược bỏ. Xem [báo cáo tổng hợp](../../docs/TAU2_DEVELOPMENT_REPORT_VI.md) và [hướng dẫn bản công khai](../../docs/TAU2_REPRODUCTION_VI.md).

Ngày 17/12/2026, ba cấu hình hoàn chỉnh có 72/72 lượt được evaluator chấm. Thêm đối chứng Qwen3.5-9B đã lưu để so sánh trên cùng 24 task. Gemma cần một cấu hình sinh riêng, được đánh dấu trong toàn bộ báo cáo.

## Kết quả

| Model | Pass | Mobile data | Service | MMS | Lượt worker | Token worker | Tool lỗi / lượt gọi tool của worker |
|---|---:|---:|---:|---:|---:|---:|---:|
| Qwen3.5-9B cũ | 24/24 (100%) | 8/8 | 6/6 | 10/10 | 430 | 4.064.120 | 0/139 |
| Qwen3.5-2B | 21/24 (87,5%) | 7/8 | 6/6 | 8/10 | 487 | 4.700.863 | 0/147 |
| Ministral 3 8B Instruct 2512 | 10/24 (41,7%) | 4/8 | 5/6 | 1/10 | 487 | 4.694.763 | 78/207 |
| Gemma 4 E4B IT, min_tokens=1 | 4/24 (16,7%) | 0/8 | 4/6 | 0/10 | 374 | 3.117.748 | 119/235 |

Các task 017, 019, 020 và 025 yêu cầu chuyển nhân viên. Cả bốn model đều pass cả bốn. Trên 20 task còn lại, Qwen 9B đạt 20, Qwen 2B đạt 17, Ministral đạt 6 và Gemma đạt 0. Gemma chuyển nhân viên ở 23 task. Task 043 kết thúc do quá nhiều lỗi và giữ nguyên điểm 0. Không có tool error phía caller trong 96 trace so sánh. Số token thấp của Gemma đi kèm nhiều lần chuyển nhân viên sớm.

**Đối chứng.** Mọi lượt dùng native LLMAgent dual-control, policy gốc, cùng English text-v1 Pilot24, seed 42, một trial, temperature 0, tối đa 150 bước, 10 lỗi và 512 token đầu ra mỗi lượt. Caller DeepSeek V4.1 Flash 1214 qua Together. Kiểm tra protocol, phiên bản, task ID, persona, policy, provider, model, số lượt gọi và reward trên từng cặp. Giữ parser và template theo model, không thêm RouterLab worker prompt, không xóa văn bản kèm tool, không dùng JEV. Cùng seed vẫn có 10/24 lời mở đầu khác nguyên văn giữa Qwen 2B và Ministral, 14/24 giữa Qwen 2B và Gemma. Không quy toàn bộ chênh lệch cho backbone.

## Ngoại lệ Gemma

Cấu hình ban đầu có 1 pass, 6 fail và 17 lượt chưa chấm do native agent trả về không có text hoặc tool call. Chỉ chạy lại 17 lượt chưa có điểm, giữ tất cả lần thử cũ. Sau đó có 2 pass, 10 fail và 12 task vẫn chưa có điểm. Không dùng 2/12 làm accuracy Pilot24. Adapter gộp ngoại lệ vào infrastructure_error. Kiểm tra stack cho thấy 29 lần ngoại lệ ở bước xác thực message. Trong 27 lần có lưu được lịch sử dở dang, sự kiện ngay trước ngoại lệ là tool không tồn tại phía assistant.

Tái hiện riêng 018 và 033 cho thấy model dừng sau một token, không có text hoặc tool. Đặt mức tối thiểu một token giúp sinh được tool call trong hai phép thử đó. Chạy **lại toàn bộ 24** từ đầu với `min_tokens=1`, các điều kiện khác giữ nguyên. Tất cả được chấm ngay lượt đầu. So sánh Gemma ở trên dùng duy nhất nhóm này, không ghép các lần thử để lấy điểm tốt nhất. Thay đổi ngưỡng sinh có thể thay đổi hành vi trong mọi lượt.

## Bằng chứng từ trace

| Tín hiệu | Qwen 9B | Qwen 2B | Ministral | Gemma min1 |
|---|---:|---:|---:|---:|
| Lượt assistant thử gọi tool chỉ có phía caller | 0 | 0 | 51 | 106 |
| Số task có hành vi trên | 0 | 0 | 18 | 24 |
| Tra cứu với `null` hoặc `YOUR_PHONE_NUMBER`, bỏ qua hoa thường | 0 | 0 | 26 | 12 |
| Số task có tra cứu số chưa khớp dãy chữ số trong lời caller trước đó | 0 | 0 | 24 | 12 |
| Số task có gọi transfer | 4 | 8 | 17 | 23 |
| Lượt sinh chạm giới hạn đầu ra | 0 | 4 | 10 | 0 |

Đếm dựa trên tên 30 công cụ của caller và trường lỗi do simulator ghi. So khớp số điện thoại chỉ là phép kiểm tra chuỗi trong lời khách trước mỗi lần tra cứu. Một task có thể thuộc nhiều nhóm, không cộng các nhóm làm số task fail. Dữ liệu ngoài tầm nhìn của assistant chỉ dùng khi phân tích offline.

- **Biết bước tiếp theo nhưng dừng.** Qwen 2B, 014 nhận ra cần chuyển từ 2G lên 4G/5G trong nội dung bàn giao nhưng đã gọi transfer. Ministral, 014 hướng dẫn caller đổi mạng, chỉnh thiết bị và thử lại tốc độ thành công. Đây là task duy nhất trong ba model mới có thể cứu thêm so với Qwen 2B bằng cách chọn model đầu episode.
- **Quên việc dang dở.** Qwen 2B, 037 nhận diện thiếu quyền SMS, chuyển sang APN ngay trong cùng câu trả lời rồi tiếp tục như thể quyền đã được xử lý. Bốn lượt bị cắt ở 512 token xuất hiện muộn hơn. Task 046 thử MMS sáu lần nhưng không kiểm tra quyền ứng dụng. Đây là hai task cả ba backbone mới cùng trượt.
- **Chọn nhầm thuê bao.** Caller cung cấp số kết thúc 2002, ứng với L1002. Ministral 006 bật roaming cho L1001, 037 nạp 2 GB trên L1001. Cả hai tool báo thành công. Phí 10 USD trong 037 thuộc thế giới mô phỏng. Gemma min1 cũng gọi bật roaming trên L1001 ở 016, 036, 037, 043, 045 và 046. Không coi tool báo thành công là bằng chứng đã phục vụ đúng thuê bao.
- **Nhầm quyền thao tác.** Gemma 002 cố dùng tool đổi chế độ mạng của caller. Dữ liệu đã hoạt động nhưng tốc độ vẫn thấp. Ministral 035 gọi hai lần bằng số giữ chỗ rồi chuyển nhân viên khi đã nhận số thật.

## Hàm ý cho dynamic routing

Trên ba model mới, hợp các task pass là **22/24**, chỉ hơn Qwen 2B một task. Đây là kết quả chọn model hoàn hảo sau khi đã biết điểm, chỉ áp dụng cho chọn một model đầu episode trên đúng các lượt đã ghi. Nó không giới hạn hệ phối hợp trong episode. Pilot này không chứng minh MAS vượt Single.

Ưu tiên Qwen 2B để kiểm tra khả năng theo dõi bằng chứng qua nhiều bước, dùng Ministral làm đối chứng về quyền tool và xác định đúng thuê bao. Nếu thêm kiểm tra quyền, định danh hoặc context, cần so với Single có cùng kiểm tra để tách lợi ích của router. Không dùng Gemma làm backbone chính lúc này. Không chọn lại mẫu theo kết quả và không coi Pilot24 là test độc lập.

## Chi phí, triển khai và tái kiểm tra

Phản hồi OpenRouter ghi nhận Qwen 2B 0,015717 USD, Ministral 0,015574 USD, Gemma min1 0,004682 USD, Gemma cấu hình cũ và các lần thử lại 0,003802 USD. Tổng caller mới khoảng **0,039775 USD**. Các lượt tái hiện riêng chỉ gọi worker Modal. Không cộng chi phí đối chứng 9B.

Theo [đơn giá Modal](https://modal.com/pricing) cho L40S, 2 core và 16 GiB, tạm tính 0,00061472 USD/giây. Lấy mốc bắt đầu và kết thúc các khối chạy theo log UTC, Qwen khoảng 617 giây, Gemma lần đầu 136 giây, Ministral 586 giây, Gemma tiếp tục và min1 khoảng 663 giây kể cả khoảng giữa hai lần. Tổng quy đổi khoảng 1,23 USD, cộng khoảng 0,74 USD nếu cả bốn phiên đều chờ đủ 300 giây. Tổng hai dịch vụ khoảng 2,01 USD theo giả định này. Không phải hóa đơn. Thời gian nạp dữ liệu cục bộ, cấp phát, build ảnh, lưu lượng và thời gian giữ container thực có thể làm thay đổi chi phí.

Ba ứng dụng riêng giữ min_containers=0, buffer_containers=0, max_containers=1, scaledown_window=300 và xác thực proxy. Đã ghim revision trong cấu hình deploy. Endpoint cũ 9B giữ nguyên.

Bảng CSV 96 lượt · JSON ghép cặp và lịch sử Gemma · Trình chạy · Tiếp tục và cấu hình Gemma · Kiểm tra offline

Từ thư mục gốc, dùng `python -B routerlab/scripts/compare_telecom_backbone_pilots.py` để tái tạo CSV và JSON từ các checkpoint đã lưu. Không cần gọi model.

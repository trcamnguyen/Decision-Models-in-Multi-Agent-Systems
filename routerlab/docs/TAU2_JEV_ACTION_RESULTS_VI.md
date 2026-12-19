# Jev-LiteMAS trên τ²-Bench · Từ phản hồi của Reviewer đến hành động của Qwen3.5-2B

> Tài liệu theo giai đoạn. Xem [kiến trúc chung Jev-LiteMAS](TAU2_DECISION_MODELS_VI.md) và [kết quả Global200](TAU2_GLOBAL200_RESULTS_VI.md) để biết quyết định hiện tại.

**Chưa nên thay Single bằng Jev-LiteMAS trên τ²-Bench.** Đã có bằng chứng Qwen3.5-2B dùng được nội dung phản hồi. Khi ưu tiên điều kiện cần thỏa trước, hai lượt chạy đều đạt 8/13, bằng Single. Tỷ lệ lặp ngay sau phản hồi giảm rõ rệt. Chi phí API cao hơn và chưa có bằng chứng nhiều expert miền thay nhau giúp giải thêm task. Dùng phiên bản này làm ứng viên nghiên cứu tiếp theo. Giữ nguyên baseline Single.

[Bản kế hoạch](TAU2_JEV_ACTION_PLAN_VI.md) · [Điểm ghép cặp của tất cả phiên bản](TAU2_JEV_ACTION_MATCHED.csv) · [Nhãn đối chiếu theo lượt](TAU2_JEV_ACTION_TRACE_LABELS_VI.csv) · [Kết quả giai đoạn trước](TAU2_JEV_FEEDBACK_RESULTS_VI.md)

Trong bảng ghép cặp, `first` và `repeat` là hai đợt ưu tiên điều kiện. `delivery` bổ sung thông tin cho JEV. `quote` kiểm tra báo giá, ô trống là không chạy. Hậu tố `_review` đếm lượt kiểm tra lệnh ghi. Hai cột `quote_reviews` và `quote_revisions` chỉ đếm lượt thẩm định và sửa báo giá trước thao tác ghi.

## 1. Câu hỏi nghiên cứu

Có ba mức bằng chứng. Expert có sử dụng thông tin cụ thể trong phản hồi hay chỉ đổi ý khi được nhắc? Việc đổi hành động có dẫn đến hoàn thành nhiều task hơn? Tác dụng đó có đủ để thay một agent đơn lẻ bằng hệ định tuyến động?

Giữ Qwen3.5-2B, JEV, caller và Reviewer DeepSeek V4.1 Flash 1214 qua Together, policy và evaluator native. Giữ nguyên quyền chọn vai và STOP. Không chạy lại toàn bộ Pilot54. Mẫu gồm toàn bộ **13 task đã gọi Reviewer** trong lần chạy Core gốc. Trong đó 10 task từng nhận REVISE. Giữ nguyên Single Dual và Core đã chấm. Chọn mẫu dựa trên hành vi của Core cũ nên dễ gặp hiện tượng các ca khó bất thường ở vòng đầu trở về mức bình thường trong lần chạy mới.

## 2. Chuyển phản hồi tới đúng thời điểm

[Hàm tạo đầu vào cho expert](../src/routerlab/tau2_jev_litemas.py) chỉ thay đổi khi có phản hồi. Đầu vào cũ đặt phản hồi ở đầu system prompt, rồi mới đến toàn bộ lịch sử. Đầu vào mới thêm một khối riêng ở cuối lượt suy luận. Khối này dùng vai user ở tầng API để tương thích với định dạng chat của model. System prompt nêu rõ đây là đánh giá nội bộ, không thể coi là sự đồng ý của khách. Khối riêng không được ghi vào lịch sử simulator, không phải một bước của caller và không được gửi sang evaluator. Harness không tự chọn tool hay sửa đối số.

[Phép thử ghép cặp](../scripts/probe_tau2_action_feedback.py) cố định các sự kiện công khai, lượt bị phản đối và nội dung Reviewer. Chọn lần sửa trực tiếp đầu tiên của mỗi tổ hợp task, vị trí lịch sử và đề xuất. Thử ba cách ban đầu rồi thêm cách thứ tư sau khi phát hiện Qwen sửa được danh sách hàng nhưng bỏ qua yêu cầu xác nhận. Bốn cách cùng được đánh giá trên 18 trạng thái Core và 4 trạng thái từ lần chạy sau. Các trạng thái bổ sung chỉ thuộc hai task cũ.

| Trên 18 trạng thái Core | Lặp | Ghi khác | Tool khác | Văn bản | Trong đó hết token | Token Qwen |
|---|---:|---:|---:|---:|---:|---:|
| Feedback đầu prompt | 11 | 1 | 0 | 6 | 0 | 189.292 |
| Cuối lượt, chỉ nhắc tự xem lại | 14 | 2 | 1 | 1 | 1 | 187.414 |
| Cuối lượt, kèm feedback cụ thể | 1 | 1 | 4 | 12 | 2 | 191.838 |
| Cuối lượt, ưu tiên điều kiện chưa thỏa | 1 | 0 | 3 | 14 | 3 | 192.058 |

Cột tool khác bao gồm cả chuyển nhân viên. Hai dòng giữa giữ cùng khung chỉ dẫn và chỉ khác việc có nội dung feedback cụ thể. Vì vậy, mức giảm lặp từ 14 xuống 1 là bằng chứng trực tiếp rằng **nội dung Reviewer tác động tới hành động của expert**. Không thể tách riêng tác động của vị trí so với cách viết khi so với dòng đầu. Mức lặp cũng chưa đủ để đánh giá đúng sai.

Đọc 18 nhóm theo tiêu chí trong kế hoạch, đầu vào cũ có 3 lượt đúng trọng tâm, 1 phần nào phù hợp và 14 chưa giải quyết. Bản ưu tiên điều kiện có 10 đúng trọng tâm, 3 phần nào phù hợp và 5 chưa giải quyết. Bảy lượt tiến bộ nằm trên 4 task. Các nhãn này là đánh giá thủ công của người thực hiện thí nghiệm sau khi xem output, chưa có người chấm độc lập. Bản mới có ba câu bị cắt ở giới hạn 512 token. Chi phí token trên cùng trạng thái tăng 1,46%.

### Đọc kỹ các trường hợp thay đổi

- **Telecom 021** chuyển từ đề xuất khôi phục đường dây sang tra cứu đúng hóa đơn để xác minh thanh toán.
- **Telecom 037** ở ba lượt 14, 26 và 30 đều hướng dẫn cấp quyền SMS cho ứng dụng nhắn tin. Đối chứng chỉ nhắc tự xem lại vẫn chọn bật roaming ở cả ba lượt.
- **Airline 021** cho thấy nguy cơ tin vào phản hồi sai. Hai chặng có giá 152 và 103 USD. Vé giá 255 USD, sau chứng chỉ 250 USD chỉ cần 5 USD. Reviewer giữ con số 55 USD của đề xuất cũ. Expert mới hỏi xác nhận nhưng vẫn ghi 55 USD bên cạnh tổng 255 USD. Không tính là sửa đúng.
- **Retail 038** trong lần chạy trước có hai tình huống bổ sung. Ở lượt 19, Qwen giữ ba cặp thay đổi thực sự và loại hai cặp có cùng mã cũ và mới. Ở lượt 22, sau khi khách nhắc tới hủy đơn, bản đầu vẫn đề xuất ghi. Bản ưu tiên điều kiện hỏi lại trước khi ghi, nhưng chưa yêu cầu khách chọn rõ giữa đổi và hủy.

[Phát lại trên bản sao RetailDB](../scripts/check_tau2_feedback_retail.py) xác nhận tool từ chối lệnh cũ và nhận lệnh mới ở lượt 19. Lệnh sửa đạt tổng 1.138,63 USD theo danh mục, hoàn 28,35 USD. Lệnh tham chiếu đạt 1.130,85 USD, hoàn 36,13 USD. Mẫu đèn khác nhau giải thích chênh lệch 7,78 USD. Đây là sửa được lỗi thực thi nhưng vẫn khác đáp án.

Khi cập nhật nhiều mặt hàng, hàm `modify_pending_order_items` của bản native đã ghim dùng biến `variant` cuối từ vòng kiểm tra để gán giá và tùy chọn trong vòng cập nhật. Trong phép kiểm tra, ba món cùng bị ghi giá 46,66 USD, dẫn đến tổng giá lưu là 622,18 USD cho cả hai lệnh. Số tiền hoàn của hai lệnh vẫn khác nhau. Không sửa simulator hay thay điểm do phát hiện này.

## 3. Đợt hội thoại mới đầu tiên

Cấu hình chọn để chạy thật là `prerequisite`. Nó yêu cầu expert xử lý điều kiện còn thiếu trước, kiểm tra ý định mới nhất, phân biệt dữ liệu cần tra và thông tin chỉ khách mới có thể xác nhận. [Runner](../scripts/run_tau2_action_feedback.py) chỉ nhận tập 13 ID đã định. [Điểm từng task](TAU2_JEV_ACTION_MATCHED.csv) và audit (audit cục bộ) được lưu riêng.

| Chỉ số | Single | Core gốc | Feedback mới |
|---|---:|---:|---:|
| Số task đạt | 8/13 | 4/13 | 8/13 |
| Đạt và không lỗi tool phía agent | 3 | 2 | 6 |
| Lỗi / lượt gọi tool phía agent | 19/125 | 8/106 | 7/120 |
| Review | 0 | 210 | 32 |
| Task hết bước | 0 | 3 | 0 |
| Token phục vụ | 5.658.818 | 8.691.477 | 4.262.732 |
| USD API theo trace, chưa gồm GPU | 0,03005 | 0,24866 | 0,10085 |

Bản mới thắng Core 4 và thua 0, McNemar chính xác hai phía p = 0,125. So với Single, thắng Airline 044 và thua Telecom 021, p = 1. Ba trong bốn ca cải thiện so với Core không gọi Reviewer lần nào ở lần chạy mới, gồm Airline 041, Airline 044 và Retail 092. Không thể quy bốn điểm tăng cho feedback.

Có 23 lượt sửa trực tiếp và một lượt quay lại sau hủy. Không lượt nào lặp nguyên lệnh ngay lập tức. 16/24 đề xuất xuất hiện lại về sau, trong đó 15 sau khi lịch sử đã đổi. Ba lệnh ghi thay thế ngay lập tức đều thuộc Airline 040 và tiếp tục bị Reviewer phản đối. Đổi đối tượng hủy liên tục là một kiểu sai khác mà chỉ số lặp nguyên lệnh bỏ sót.

Ở Telecom 037, sau phản hồi đề nghị kiểm tra quyền ứng dụng, khách kiểm tra và cấp quyền SMS thành công. Tuy nhiên, MMS chỉ hoạt động sau khi JEV cho qua lệnh bật roaming ở lượt 45, sau sáu lần Reviewer phản đối. Do đó không thể mặc định Reviewer luôn đúng. Ở Retail 038, agent thực sự hỏi lại khách rồi gửi lệnh ba mặt hàng hợp lệ, nhưng chọn sai biến thể đèn. Ở Telecom 021, sau khi mở đường dây, JEV dừng khi khách chưa khởi động lại máy. Kiểm tra kết nối thất bại.

## 4. Kiểm tra quyết định STOP

Trong [phép thử 22 trạng thái sau thao tác ghi](../scripts/probe_tau2_visibility.py), JEV đã chọn STOP ở 4 lượt gốc. Khi cho quyết định lại trên cùng dữ liệu, JEV chọn STOP 5 lần. [Biến thể bổ sung thông tin](../src/routerlab/tau2_jev_visibility.py) nêu rằng khách chưa thấy kết quả tool và STOP sẽ không gửi thêm tin nào. JEV chọn expert trong cả 22 lượt. Không có điều kiện chặn STOP. Caller, expert, màn hình xét nháp và Reviewer không nhận trường này. Phép thử tốn 0,01114 USD.

[Kiểm tra native](../scripts/run_tau2_visibility.py) chạy xen kẽ một lần lặp của cấu hình ưu tiên điều kiện và một lần có thông tin bổ sung, cùng 13 ID. Không gộp hai lần dùng cùng ID thành mẫu độc lập. Xem [bảng từng task](TAU2_JEV_ACTION_MATCHED.csv) và tổng hợp (audit cục bộ).

| Chỉ số | Single | Core gốc | Ưu tiên điều kiện | Lặp lại | Bổ sung thông tin cho JEV |
|---|---:|---:|---:|---:|---:|
| Đạt | 8 | 4 | 8 | 8 | 7 |
| Đạt và không lỗi tool phía agent | 3 | 2 | 6 | 7 | 6 |
| Lỗi tool phía agent | 19 | 8 | 7 | 4 | 4 |
| Lỗi sau khi loại gọi sai miền | 9 | 8 | 7 | 4 | 4 |
| STOP ngay sau thao tác ghi / số lần có thể quan sát | — | 1/26 | 4/22 | 4/18 | 0/21 |
| Lặp lệnh ngay sau trả sửa hoặc hủy | — | 185/198 | 0/24 | 0/15 | 0/11 |
| Cùng đề xuất xuất hiện lại ở bất kỳ lượt sau | — | 195/198 | 16/24 | 10/15 | 10/11 |
| Token phục vụ, triệu | 5,659 | 8,691 | 4,263 | 3,547 | 3,198 |
| USD API theo trace | 0,03005 | 0,24866 | 0,10085 | 0,08563 | 0,08565 |

**Tác động đã thấy.** Hai đợt cùng cấu hình đều đạt 8/13. Có bốn ID đổi điểm giữa hai đợt. Ghép từng task, bản bổ sung thông tin thắng bản lặp ở Airline 021, thua ở Retail 030 và Airline 044. Cả ba hội thoại đã khác nhau trước khi trường mới có hiệu lực. Ở Airline 021, hai đợt đã đặt hai chuyến bay khác nhau. Ở Retail 030, biến thể ván trượt đã khác nhau ở thao tác ghi đầu tiên. Ở Airline 044, chỉ một bên thực thi hủy chỗ. Không quy chênh lệch một điểm cho thay đổi thông tin.

Trong Telecom 021, nhánh mới hướng dẫn khởi động lại máy sau khi mở đường dây, khách xác minh kết nối và task đạt. Bản lặp cũng đạt bằng cách hướng dẫn tháo lắp lại SIM. Giữ trường bổ sung như tùy chọn nghiên cứu, chưa chọn làm mặc định.

**Tín hiệu về chuyên môn hóa.** Mỗi task chỉ có một expert miền trong cả ba đợt mới, dù JEV vẫn được chọn lại ở mỗi bước. Trong 12 lỗi giảm được giữa Single và đợt mới đầu tiên, 10 là chênh lệch số lỗi sai miền. Phân quyền tool theo miền có thể giải thích phần lớn chênh lệch đó. Chưa cô lập được phần tăng thêm của việc định tuyến liên tục so với chọn miền một lần.

**Điểm cần lưu ý về độ ổn định.** Lần lặp và đợt bổ sung đều không gặp trần bước. Mức lặp ngay sau feedback bằng 0 vẫn tái hiện. Dù vậy, ở Airline 021 trong lần lặp, expert sửa khoản thẻ từ 0 thành 11 USD sau khi khách chọn chứng chỉ 250 USD cho vé 261 USD. Task trượt vì trước đó đã chọn cặp chuyến khác với tham chiếu. Sửa đúng một lỗi chưa đảm bảo đúng toàn bộ yêu cầu.

## 5. Kiểm tra sai sót trước khi xin xác nhận

Từ trace đã quan sát, nếu agent báo giá sai thì khách có thể đồng ý với một phương án mà họ sẽ từ chối nếu được báo giá đúng. Review ở thời điểm gọi tool ghi có thể diễn ra sau khi khách đã đổi quyết định. [Bản thử nghiệm](../src/routerlab/tau2_jev_quote_agent.py) nhận diện câu trả lời có số tiền hoặc số thập phân hai chữ số trước nháp ghi đầu tiên, dùng JEV để chọn PASS hoặc ESCALATE. Nếu Reviewer yêu cầu sửa, cùng Qwen viết lại câu trả lời một lần. Chỉ câu cuối được gửi cho khách. Đây là quy tắc nhận diện ứng viên đơn giản, có thể bỏ sót giá không kèm đơn vị hoặc chọn nhầm số thập phân.

[Thử trên 15 thông điệp cũ](../scripts/probe_tau2_quote.py), JEV chuyển 7/15. Để kiểm tra bỏ sót, cho Reviewer độc lập xem cả 15 và yêu cầu sửa 10. JEV chuyển 6 trong 10 lượt này. Bốn bất đồng không phải bốn lỗi đã được xác nhận bằng đáp án. Reviewer có thể đưa ra nhận xét sai. Ví dụ ở Retail 038, nhận xét về biến thể ba lô tự mâu thuẫn về tình trạng còn hàng.

[Chạy native](../scripts/run_tau2_quote.py) cho toàn bộ sáu ID có báo giá trong đợt đầu. Lần này chỉ thông điệp được JEV chọn mới đi qua Reviewer. Kết quả (audit cục bộ) có 14 lần sàng lọc báo giá, 7 review và 6 lần viết lại. Sáu bản nháp được thay thế đã được cộng riêng vào chi phí, gồm 60.727 token Qwen. Phiên bản này dùng cơ chế ưu tiên điều kiện, giữ đầu vào router ban đầu.

| Task | Single | Core | Ưu tiên điều kiện | Lặp lại | Thêm thông tin cho JEV | Review báo giá |
|---|---:|---:|---:|---:|---:|---:|
| Airline 013 | 0 | 0 | 0 | 0 | 0 | 1 |
| Airline 021 | 1 | 1 | 1 | 0 | 1 | 1 |
| Retail 030 | 0 | 0 | 0 | 1 | 0 | 1 |
| Retail 038 | 0 | 0 | 0 | 0 | 0 | 0 |
| Retail 092 | 1 | 0 | 1 | 1 | 1 | 0 |
| Telecom 021 | 1 | 0 | 0 | 1 | 1 | 0 |
| **Tổng** | **3** | **1** | **2** | **3** | **3** | **3** |

- **Airline 013.** Single báo 600 USD rồi thực hiện nâng hạng có phí 1.200 USD. Trong nhánh mới, tại vị trí 14, Reviewer chỉ ra phải sử dụng giá khách đã đặt thay cho giá economy tìm thấy hiện tại. Expert tính đúng [(350 − 122) + (499 − 127)] × 2 = 1.200 USD. Khách từ chối vì trần chi tiêu là 650 USD. Cuối cùng chỉ thêm hành lý. Đây là task duy nhất trong 13 ID mà chỉ nhánh báo giá đạt trong các cấu hình ở bảng trên.
- **Retail 030.** Reviewer tìm thấy biến thể ván trượt bị bỏ sót. Expert trình bày đủ ba mẫu tre ngắn hơn. Khách chọn mẫu 208,60 USD và hai lệnh đổi hàng đạt. Phản hồi tại vị trí 26 vẫn chạm trần 512 token. Bản lặp không kiểm tra báo giá cũng đạt task này. Không quy riêng điểm cho Reviewer.
- **Airline 021.** Expert bỏ chuyến 7 giờ sáng bị mô tả nhầm thành buổi tối và tính đúng 255 và 261 USD. Câu sửa lại nói cả hai chuyến khởi hành lúc 19 giờ, trong khi HAT218 khởi hành lúc 18 giờ. Giờ đến cuối hành trình cũng sai. Điểm native bằng 1 không bảo đảm mọi lời tư vấn đều đúng.
- **Retail 092 và Telecom 021.** Nhánh báo giá thua Single trên cả hai. Retail 092 có ba lần JEV chọn PASS, Telecom 021 không phát sinh sàng lọc giá. Cả hai kết thúc bằng chuyển nhân viên. Không có lời sửa báo giá nào để quy hai thất bại này cho cơ chế viết lại.

## 6. Quyết định sử dụng

1. **Giữ phương án ưu tiên điều kiện chưa thỏa** trong nghiên cứu Jev-LiteMAS. Bản này có bằng chứng mạnh nhất về việc chuyển tiếp phản hồi thành hành động cụ thể, giảm vòng lặp và giảm token. Ở hai lần chạy cùng cấu hình, token phục vụ thấp hơn Single khoảng 24,7% và 37,3%. API cao gấp khoảng 3,36 và 2,85 lần. Giá API chưa bao gồm chi phí GPU.
2. **Giữ hai biến thể còn lại ở mức thử nghiệm.** Làm rõ khách chưa thấy kết quả tool thay đổi hành vi STOP nhưng chưa tăng điểm. Kiểm tra báo giá cho thấy một ca tránh được quyết định vượt ngân sách và một ca bổ sung lựa chọn còn thiếu. Đồng thời có câu sửa thêm lỗi mới. Trên sáu ID ghép cặp, nhánh báo giá dùng 2,172 triệu token phục vụ và 0,05545 USD API so với 2,498 triệu token và 0,01655 USD của Single.
3. **Chưa thay Single.** Mức tăng từ 4 lên 8 thuộc so sánh với Core cũ. Hai lần đạt 8/13 bằng điểm Single và chưa vượt nó ổn định. Thậm chí nếu đạt 13/13, chỉ có tối đa năm cặp thắng trước Single 8/13, p hai phía nhỏ nhất là 0,0625. Đây là mẫu phát triển đã dùng để chọn thiết kế. Không tạo điểm tổng bằng cách lấy kết quả tốt nhất của từng ID. Các kiểm định là thăm dò.
4. **Dừng chi cho cùng nhóm này.** Nếu tiếp tục nghiên cứu, đối chứng hữu ích nhất là chọn miền một lần rồi dùng cùng bộ tool và cùng cơ chế phản hồi. So với việc cho JEV chọn lại sau từng bước trên tập chưa dùng để thiết kế, đối chứng đó mới giúp tách giá trị của định tuyến liên tục. Không triển khai thêm trong ngân sách và phạm vi lần này.

## 7. Cách kiểm tra và giới hạn chi phí

Đã chạy 88 lượt Qwen qua bốn cách biểu diễn trên 22 trạng thái, 44 quyết định JEV phát lại, 15 phép thử báo giá và **45 episode native mới trên 13 ID** (13 + 13 + 13 + 6). Bản chạy đầu của phép kiểm tra STOP bị gián đoạn sau một lỗi gắn agent ở khâu khởi tạo, không có episode được chấm. Đã giữ log riêng, sửa và kiểm thử trước khi chạy hai nhánh ở thư mục `paired`. Có 9 lần thử lại do giới hạn tốc độ của DeepSeek trong cặp chạy này. Không coi chúng là trial mới.

Tổng phí API trên các trace đã chấm và hai phép phát lại có API là khoảng **0,34721 USD**. Tính cả sàng lọc, Reviewer, caller và evaluator. Giữa hai lần đọc đầu và cuối, số dư toàn tài khoản OpenRouter giảm 0,67885 USD. Phần chênh lệch chưa phân bổ được cho thí nghiệm, có cả khoảng gián đoạn phiên. Không cộng hai số. Sau thời gian chờ tắt GPU, Modal báo ứng dụng Qwen còn 0 tác vụ, mức sử dụng credit tăng **1,69 USD** trên toàn workspace và phí ngoài credit là 0 USD. Mức này bao gồm cả thời gian chờ, có thể chịu độ trễ ghi nhận và hoạt động khác.

Đã chạy 43 kiểm thử `test_tau2*.py` trong môi trường native và kiểm tra lại 88 output của phép thử ghép cặp. Không gửi lại episode nào đã có điểm trong cùng đợt.

Các lệnh sau chạy offline từ gốc workspace, cần trace gốc cục bộ. Các runner mới chỉ gọi model với `--run`. Các nguồn và kết quả cũ được giữ riêng. Mã Core vẫn dùng `original` theo mặc định để tránh âm thầm thay đổi cấu hình khác. Dùng `revision_mode="prerequisite"` như [runner chính](../scripts/run_tau2_action_feedback.py) khi áp dụng cơ chế đề xuất.

```powershell
python -B routerlab/scripts/audit_tau2_action_probe.py
python -B routerlab/scripts/audit_tau2_visibility.py
python -B routerlab/scripts/audit_tau2_quote.py
```

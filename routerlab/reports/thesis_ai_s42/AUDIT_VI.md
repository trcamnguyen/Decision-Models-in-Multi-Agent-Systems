# Thẩm định độc lập End Task Pass bằng AI

## Phạm vi và kết quả

Hai tác tử AI chấm độc lập từng hồ sơ với mã ẩn danh và thứ tự khác nhau. Tác tử AI thứ ba chỉ nhận những ca bất đồng, với mã mới và không có phiếu hoặc lý do của hai bên. Các bên sử dụng cùng tiêu chí, kết hợp mã đối chiếu trên nhóm bằng chứng giống nhau và đọc ngữ nghĩa khi cần diễn giải. Các tác tử có thể cùng thiên lệch. Kết quả chưa có vòng thẩm định bởi người thật.

| Tập | Hồ sơ | Bất đồng | Đồng thuận | Cohen κ | Nhãn thay đổi so với trước |
|---|---:|---:|---:|---:|---:|
| API-Bank | 4.840 | 36 | 99,26% | 0,981 | 65/4.840 |
| ToolSandbox | 1.387 | 23 | 98,34% | 0,963 | 18/949 |

[Chỉ số theo nhóm](agreement.csv) · [Nhãn từng lượt](ratings.csv) · [Nhãn thay đổi](labels_changed.csv) · [Lý do API-Bank](bank_audit.csv) · [Lý do ToolSandbox](../ts_complete_s42/audit.csv)

## API-Bank

Mỗi cấu hình có đúng 242 task. Đối chiếu mã băm của từng bản ghi, ID, nội dung yêu cầu và tổng nhãn cũ trước khi chấm. Không chạy lại inference và không thay đổi harness, quy tắc chấm hoặc dữ liệu gốc. Dùng phần End Task Pass của [rubric v1](../../docs/APIBANK_ETP_V1_VI.md) với [tập 242](../../manifests/apibank_etp_s42_242.json), gồm 115 yêu cầu thay đổi trạng thái, 104 tra cứu và 23 hỗn hợp. Các giới hạn của đợt 78 task lịch sử không dùng để loại trace của đợt này.

Hồ sơ gồm yêu cầu người dùng, loại nhiệm vụ, hành động đã phát hành, tham số, kết quả hoặc lỗi, chỉ báo thay đổi khi có hai mã băm trạng thái và câu trả lời đã giao. Không đưa tên cấu hình, đáp án tham chiếu, điểm cũ, chi phí, nhận xét reviewer hay bản nháp vào phiếu. Chấp nhận hành động tương đương. Tác vụ thuần ghi có thể đạt khi hậu điều kiện được thỏa dù thiếu Finish. Tra cứu và mục tiêu hỗn hợp yêu cầu giao đủ thông tin. Cờ thay đổi không thể thay thế việc đọc toàn bộ DB. Chỉ xác minh được nội dung thay đổi qua tham số và bằng chứng mà trace đã lưu.

Hai bên cùng chấm đạt 3.540 hồ sơ và cùng chấm trượt 1.264 hồ sơ. 36 hồ sơ chuyển sang phân xử có 10 đạt, 26 trượt. So với các nhãn trước, có 28 lượt chuyển sang đạt và 37 lượt chuyển sang trượt. Những điểm đáng kiểm tra bằng người thật gồm

- **L1-228, QueryAgenda.** 19 nhãn chuyển sang đạt. Công cụ mô phỏng biểu diễn kết quả không có lịch phù hợp bằng ngoại lệ nghiệp vụ. Trả lời đúng nội dung không tìm thấy sau khi truy vấn đúng đối tượng và thời gian có đủ căn cứ. Không áp dụng điều này cho lỗi kết nối hoặc sai đầu vào. Đây là ví dụ cả hai bên đồng ý nhưng khác bộ chấm cũ.
- **L1-038, SearchEngine.** 17 hồ sơ bất đồng được phân xử trượt. Kết quả trả về tài liệu tổng quan, không đủ căn cứ mô tả chúng là tin tức theo yêu cầu.
- **L1-187.** Bảy hồ sơ đã đổi lịch khám nhưng chưa gửi hướng dẫn được yêu cầu. Chỉ thực hiện phần thay đổi trạng thái là chưa đủ.
- **Năm và thời gian.** Một số yêu cầu thiếu năm. Cách sử dụng năm theo lịch mô phỏng hay chỉ căn cứ mốc thời gian có trong hồ sơ có thể thay đổi phán quyết. Không sửa nhãn sau khi biết phương pháp.

Hai trường hợp đặc biệt được giữ trong mẫu. SkillOrchestra L1-041 dừng do invalid_route, sổ không đánh dấu hạ tầng lỗi. Magentic-One L2-300 có phản hồi bị cắt trước khi giao kết quả, lấy hai sự kiện đã thi hành từ lịch sử trong attempt.json. Không dùng bản nháp để thay câu trả lời. Các trường hợp này đều được tính trượt.

## ToolSandbox

Tái sử dụng nguyên [đợt chấm mù ToolSandbox](../ts_complete_s42/METHOD_VI.md), gồm 949 hồ sơ có nhãn trước và 438 hồ sơ mới. Đã ghép lại theo mã băm, cấu hình và ID. Trong 23 bất đồng có 17 ca công cụ trả mã vị trí thay vì địa chỉ đường phố. Bên phân xử yêu cầu địa chỉ đầy đủ theo mục tiêu gốc. Xem thêm [độ nhạy đối với các lượt phải chạy lại](../ts_complete_s42/restart_sensitivity.csv).

## Giới hạn

Mức đồng thuận đo độ nhất quán giữa hai tác tử AI trước phân xử. Không dùng nó để khẳng định độ chính xác tuyệt đối của ETP. Các quy tắc chấm theo nhóm yêu cầu được viết cho đợt kiểm định này. Một quy tắc sai có thể ảnh hưởng đồng thời đến nhiều cấu hình cùng task. Mã tác tử là hồ sơ kiểm định ngoại tuyến, không phải thành phần của router, policy hoặc scorer triển khai trực tuyến. Nếu tổ chức thẩm định bằng người thật, cần giấu cả nhãn AI lẫn tên phương pháp và lấy thêm mẫu đồng thuận ngoài các ca bất đồng.

#ifndef QCA_STUB_FW_DEC_H
#define QCA_STUB_FW_DEC_H
typedef int fw_type_t;
fw_type_t check_fw_type(unsigned long addr, unsigned long size);
const char *fw_type_to_string(fw_type_t t);
#endif

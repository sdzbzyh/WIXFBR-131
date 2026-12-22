/* compat/net.h — U-Boot net 核心 API 兼容（实现见 ../netglue.c 与 vendor_net/arp.c）
 * 签名/常量逐字对齐 u-boot-2016/include/net.h（sdzbzyh/uboot-qsdk12.5-build）。 */
#ifndef COMPAT_NET_H
#define COMPAT_NET_H
#include <common.h>

#define PROT_IP   0x0800
#define PROT_ARP  0x0806
#define IPPROTO_ICMP 1
#define IPPROTO_TCP  6
#define IPPROTO_UDP  17
#define IP_FLAGS_DFRAG 0x4000
#define IP_OFFS 0x1FFF
#define PKTSIZE 2048
#define PKTSIZE_ALIGN 2048
#define ARCH_DMA_MINALIGN 16
#define PKTALIGN ARCH_DMA_MINALIGN
#define ARP_ETHER 1
#define ARP_HLEN 6
#define ARP_PLEN 4
#define ARP_HDR_SIZE 28
#define ARPOP_REQUEST 1
#define ARPOP_REPLY 2
enum net_loop_state { NETLOOP_CONTINUE, NETLOOP_RESTART, NETLOOP_SUCCESS, NETLOOP_FAIL };
#define IP_FLAGS 0xE000
#ifndef CONFIG_SYS_RX_ETH_BUFFER
#define CONFIG_SYS_RX_ETH_BUFFER 8
#endif

struct in_addr { __be32 s_addr; } __packed;

struct ethernet_hdr {
    u8 et_dest[6];
    u8 et_src[6];
    __be16 et_protlen;
} __packed;

struct ip_hdr {
    u8 ip_hl_v;
    u8 ip_tos;
    __be16 ip_len;
    __be16 ip_id;
    __be16 ip_off;
    u8 ip_ttl;
    u8 ip_p;
    __be16 ip_sum;
    struct in_addr ip_src;
    struct in_addr ip_dst;
} __packed;

struct udp_hdr {
    __be16 udp_src;
    __be16 udp_dst;
    __be16 udp_len;
    __be16 udp_xsum;
} __packed;

struct ip_udp_hdr {
    u8 ip_hl_v;
    u8 ip_tos;
    __be16 ip_len;
    __be16 ip_id;
    __be16 ip_off;
    u8 ip_ttl;
    u8 ip_p;
    __be16 ip_sum;
    struct in_addr ip_src;
    struct in_addr ip_dst;
    __be16 udp_src;
    __be16 udp_dst;
    __be16 udp_len;
    __be16 udp_xsum;
} __packed;

struct arp_hdr {
    __be16 ar_hrd;
    __be16 ar_pro;
    u8 ar_hln;
    u8 ar_pln;
    __be16 ar_op;
    u8 ar_sha[6];
    struct in_addr ar_spa;
    u8 ar_tha[6];
    struct in_addr ar_tpa;
} __packed;

#define IP_HDR_SIZE ((int)sizeof(struct ip_hdr))
#define UDP_HDR_SIZE ((int)sizeof(struct udp_hdr))
#define IP_UDP_HDR_SIZE (IP_HDR_SIZE + UDP_HDR_SIZE)
#define ETHER_HDR_SIZE ((int)sizeof(struct ethernet_hdr))

/* net 状态全局（netglue.c 定义） */
extern struct in_addr net_ip, net_netmask, net_gateway, net_server_ip, net_dns_server;
extern u8 net_ethaddr[6], net_null_ethaddr[6], net_bcast_ethaddr[6];
extern u8 *net_tx_packet;
extern u16 net_our_vlan;

/* 头构建/发送 */
void net_init(void);
int net_send_packet(u8 *pkt, int len);
int net_set_ether(u8 *xet, const u8 *dest_ethaddr, u32 prot);
void net_set_ip_header_tcp(u8 *pkt, struct in_addr dest, struct in_addr source,
                           u16 pkt_len, u8 proto);
void net_set_udp_header(u8 *pkt, struct in_addr dest, int dport, int sport, int len);
void net_set_ip_header(u8 *pkt, struct in_addr dest, struct in_addr source);
u16 compute_ip_checksum(void *p, int len);
void net_copy_ip(void *to, struct in_addr *from);

/* 未对齐 IP/32 读写（net.h 原件语义：memcpy） */
static inline struct in_addr net_read_ip(void *from) {
    struct in_addr ip;
    memcpy((void *)&ip, (void *)from, sizeof(ip));
    return ip;
}
static inline void net_write_ip(void *to, struct in_addr ip) {
    memcpy(to, (void *)&ip, sizeof(ip));
}
/* IP 串转换（netglue.c） */
struct in_addr string_to_ip(const char *s);
void ip_to_string(struct in_addr x, char *s);

/* UDP 分发（rxhand_f：sip 按值 struct in_addr） */
typedef void rxhand_f(u8 *pkt, unsigned dport, struct in_addr sip,
                      unsigned sport, unsigned len);
rxhand_f *net_get_udp_handler(void);
void net_set_udp_handler(rxhand_f *f);
rxhand_f *net_get_arp_handler(void);
void net_set_arp_handler(rxhand_f *f);
void net_clear_handlers(void);
void net_set_state(enum net_loop_state s); /* NetLoop 状态桩 */
int net_update_ether(struct ethernet_hdr *et, u8 *addr, u32 prot);

/* 未对齐 32 位读（memcpy，网络字节序返回）。形参用 void*：传 packed 结构成员
 * 地址时不触发 -Waddress-of-packed-member 告警。 */
static inline u32 net_read_u32(const void *from) {
    u32 l;
    memcpy(&l, from, sizeof(l));
    return l;
}

/* 收包分发（netglue.c） */
void net_rx_input(u8 *pkt, int len);
#endif

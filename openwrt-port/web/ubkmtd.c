/*
 * ubkmtd — uBootKit MTD 擦写/读回助手（WIXFBR-131 移植版）
 *
 * 用法：
 *   ubkmtd info <dev>            打印 size= erasesize=
 *   ubkmtd write <dev> <file>    按擦除块 擦除→写入→整块读回比对
 *   ubkmtd cmp <dev> <file>      只读比对（读回 vs 文件）
 *   ubkmtd read <dev> <file> <len>  读出保存
 *
 * 仅被 /ubootkit CGI 在用户显式确认后调用；目标分区由调用方白名单限定。
 * 不做任何环境变量、U-Boot、jffs2、dsd 分区操作。
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <errno.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <stdint.h>

/* linux/mtd/mtd-user.h（MIPS32 布局，手动定义以避免头文件差异） */
#define MEMGETINFO   _IOR('M', 1, struct mtd_info_user)
#define MEMERASE     _IOW('M', 2, struct erase_info_user)

struct mtd_info_user {
	uint8_t type;
	uint32_t flags;
	uint32_t size;
	uint32_t erasesize;
	uint32_t writesize;
	uint32_t oobsize;
	uint64_t padding;
};

struct erase_info_user {
	uint32_t start;
	uint32_t length;
};

static int mtd_info(int fd, struct mtd_info_user *mi)
{
	memset(mi, 0, sizeof(*mi));
	return ioctl(fd, MEMGETINFO, mi);
}

static int do_info(const char *dev)
{
	struct mtd_info_user mi;
	int fd = open(dev, O_RDONLY);
	if (fd < 0) { fprintf(stderr, "open %s: %s\n", dev, strerror(errno)); return 1; }
	if (mtd_info(fd, &mi)) { fprintf(stderr, "MEMGETINFO: %s\n", strerror(errno)); close(fd); return 1; }
	printf("size=%u erasesize=%u writesize=%u\n", mi.size, mi.erasesize, mi.writesize);
	close(fd);
	return 0;
}

static int do_write(const char *dev, const char *file)
{
	struct mtd_info_user mi;
	struct stat st;
	int dfd, ffd;
	uint32_t off;
	char *eb = NULL, *rb = NULL;
	int rc = 1;

	dfd = open(dev, O_RDWR);
	if (dfd < 0) { fprintf(stderr, "open %s: %s\n", dev, strerror(errno)); return 1; }
	if (mtd_info(dfd, &mi)) { fprintf(stderr, "MEMGETINFO: %s\n", strerror(errno)); goto out; }
	ffd = open(file, O_RDONLY);
	if (ffd < 0) { fprintf(stderr, "open %s: %s\n", file, strerror(errno)); goto out; }
	if (fstat(ffd, &st)) { fprintf(stderr, "stat: %s\n", strerror(errno)); close(ffd); goto out; }
	if ((uint32_t)st.st_size > mi.size) {
		fprintf(stderr, "image %lld > partition %u\n", (long long)st.st_size, mi.size);
		close(ffd);
		goto out;
	}
	if (mi.erasesize == 0 || mi.erasesize > 4 * 1024 * 1024) {
		fprintf(stderr, "bad erasesize %u\n", mi.erasesize);
		close(ffd);
		goto out;
	}

	eb = malloc(mi.erasesize);
	rb = malloc(mi.erasesize);
	if (!eb || !rb) { close(ffd); goto out; }

	for (off = 0; off < (uint32_t)st.st_size; off += mi.erasesize) {
		struct erase_info_user ei;
		uint32_t chunk = mi.erasesize;
		ssize_t n;

		if (off + chunk > (uint32_t)st.st_size)
			chunk = (uint32_t)st.st_size - off;

		/* 读入整块（不足补 0xFF） */
		memset(eb, 0xFF, mi.erasesize);
		if (pread(ffd, eb, chunk, off) != (ssize_t)chunk) {
			fprintf(stderr, "read image @%u: %s\n", off, strerror(errno));
			goto outc;
		}

		/* 擦除 */
		ei.start = off;
		ei.length = mi.erasesize;
		if (ioctl(dfd, MEMERASE, &ei)) {
			fprintf(stderr, "erase @%u: %s\n", off, strerror(errno));
			goto outc;
		}

		/* 写入 */
		if (pwrite(dfd, eb, mi.erasesize, off) != (ssize_t)mi.erasesize) {
			fprintf(stderr, "write @%u: %s\n", off, strerror(errno));
			goto outc;
		}

		/* 读回比对 */
		memset(rb, 0, mi.erasesize);
		n = pread(dfd, rb, mi.erasesize, off);
		if (n != (ssize_t)mi.erasesize || memcmp(rb, eb, mi.erasesize)) {
			fprintf(stderr, "verify FAILED @%u\n", off);
			goto outc;
		}
		fprintf(stderr, "ok @%u (0x%x)\n", off, off);
	}

	/* 尾部擦除剩余区域标记（可选：保持原样，不触碰） */
	printf("written %lld bytes to %s, verified\n", (long long)st.st_size, dev);
	rc = 0;
outc:
	close(ffd);
out:
	free(eb);
	free(rb);
	close(dfd);
	return rc;
}

static int do_cmp(const char *dev, const char *file)
{
	struct mtd_info_user mi;
	struct stat st;
	int dfd, ffd;
	uint32_t off;
	char *a = NULL, *b = NULL;
	int rc = 1;

	dfd = open(dev, O_RDONLY);
	if (dfd < 0) { fprintf(stderr, "open %s: %s\n", dev, strerror(errno)); return 1; }
	if (mtd_info(dfd, &mi)) goto out;
	ffd = open(file, O_RDONLY);
	if (ffd < 0) { fprintf(stderr, "open %s: %s\n", file, strerror(errno)); goto out; }
	if (fstat(ffd, &st)) { close(ffd); goto out; }
	if ((uint32_t)st.st_size > mi.size) { close(ffd); goto out; }

	a = malloc(mi.erasesize);
	b = malloc(mi.erasesize);
	if (!a || !b) { close(ffd); goto out; }

	for (off = 0; off < (uint32_t)st.st_size; off += mi.erasesize) {
		uint32_t chunk = mi.erasesize;
		if (off + chunk > (uint32_t)st.st_size)
			chunk = (uint32_t)st.st_size - off;
		if (pread(ffd, a, chunk, off) != (ssize_t)chunk) { close(ffd); goto out; }
		if (pread(dfd, b, chunk, off) != (ssize_t)chunk) { close(ffd); goto out; }
		if (memcmp(a, b, chunk)) {
			fprintf(stderr, "mismatch @%u\n", off);
			close(ffd);
			goto out;
		}
	}
	printf("match %lld bytes\n", (long long)st.st_size);
	rc = 0;
	close(ffd);
out:
	free(a);
	free(b);
	close(dfd);
	return rc;
}

static int do_read(const char *dev, const char *file, uint32_t len)
{
	int dfd = open(dev, O_RDONLY);
	int ffd;
	uint32_t off;
	char buf[65536];
	if (dfd < 0) { fprintf(stderr, "open %s: %s\n", dev, strerror(errno)); return 1; }
	ffd = open(file, O_WRONLY | O_CREAT | O_TRUNC, 0600);
	if (ffd < 0) { fprintf(stderr, "open %s: %s\n", file, strerror(errno)); close(dfd); return 1; }
	for (off = 0; off < len; off += sizeof(buf)) {
		uint32_t want = sizeof(buf);
		ssize_t got;
		if (off + want > len) want = len - off;
		got = pread(dfd, buf, want, off);
		if (got <= 0) break;
		if (write(ffd, buf, got) != got) break;
	}
	close(ffd);
	close(dfd);
	printf("read %u bytes from %s\n", len, dev);
	return 0;
}

int main(int argc, char **argv)
{
	if (argc >= 3 && !strcmp(argv[1], "info"))
		return do_info(argv[2]);
	if (argc >= 4 && !strcmp(argv[1], "write"))
		return do_write(argv[2], argv[3]);
	if (argc >= 4 && !strcmp(argv[1], "cmp"))
		return do_cmp(argv[2], argv[3]);
	if (argc >= 5 && !strcmp(argv[1], "read"))
		return do_read(argv[2], argv[3], (uint32_t)strtoul(argv[4], NULL, 0));
	fprintf(stderr, "usage: ubkmtd info|write|cmp|read ...\n");
	return 1;
}

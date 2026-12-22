/* SPDX-License-Identifier: GPL-2.0 */
/*
 * Copyright (C) 2026 Yuzhii0718
 *
 * All rights reserved.
 *
 * This file is part of the project bl-mt798x-dhcpd
 * You may not use, copy, modify or distribute this file except in compliance with the license agreement.
 *
 * Failsafe environment management
 */

/*
 * Modified by: chenxin527
 */

#include <common.h>
#include <environment.h>
#include <errno.h>
#include <malloc.h>
#include <net/httpd.h>

#include "modules.h"

#define ENV_NAME_MAX_LEN 128

static void failsafe_env_free_session(enum httpd_uri_handler_status status,
	struct httpd_response *response)
{
	if (status != HTTP_CB_CLOSED)
		return;

	if (response->session_data) {
		free(response->session_data);
		response->session_data = NULL;
	}
}

static void failsafe_http_reply_text(struct httpd_response *response, int code,
	const char *text)
{
	response->status = HTTP_RESP_STD;
	response->data = text ? text : "";
	response->size = strlen(response->data);
	response->info.code = code;
	response->info.connection_close = 1;
	response->info.content_type = "text/plain";
}

/* WIXFBR-131：env 写入同样走 PIN 写门（failsafe_beceem.c）。 */
extern int ubkk_write_unlocked(void);

static int env_write_blocked(struct httpd_response *response)
{
	if (ubkk_write_unlocked())
		return 0;
	failsafe_http_reply_text(response, 403,
		"写入已锁定：先打开 /unlock 输入串口上的 4 位 PIN / locked: open /unlock");
	return 1;
}

/* 变量名/值不得含控制字符；名不得含空格或 '=' */
static int env_text_ok(const char *s, int is_name)
{
	for (; *s; s++) {
		unsigned char c = (unsigned char)*s;

		if (c < 0x20 || c == 0x7f)
			return 0;
		if (is_name && (c == ' ' || c == '='))
			return 0;
	}
	return 1;
}

static int failsafe_env_get_form_value(struct httpd_request *request,
	const char *key, char **out, size_t max_len, bool allow_empty)
{
	struct httpd_form_value *v;
	char *buf;
	size_t n;

	if (!request || !key || !out)
		return -EINVAL;

	v = httpd_request_find_value(request, key);
	if (!v || !v->data) {
		if (allow_empty) {
			buf = strdup("");
			if (!buf)
				return -ENOMEM;
			*out = buf;
			return 0;
		}
		return -EINVAL;
	}

	n = v->size;
	if (!allow_empty && !n)
		return -EINVAL;
	if (n > max_len)
		return -E2BIG;

	buf = malloc(n + 1);
	if (!buf)
		return -ENOMEM;

	memcpy(buf, v->data, n);
	buf[n] = '\0';
	*out = buf;
	return 0;
}

static char *failsafe_env_export_text(size_t *out_len)
{
	env_t *envbuf;
	char *out;
	size_t out_sz, i, n;

	if (out_len)
		*out_len = 0;

	envbuf = malloc(sizeof(*envbuf));
	if (!envbuf)
		return NULL;

	if (env_export(envbuf)) {
		free(envbuf);
		return NULL;
	}

	out_sz = ENV_SIZE + 2;
	out = malloc(out_sz);
	if (!out) {
		free(envbuf);
		return NULL;
	}

	n = 0;
	for (i = 0; i < ENV_SIZE - 1 && n < out_sz - 1; i++) {
		if (envbuf->data[i] == '\0' && envbuf->data[i + 1] == '\0')
			break;

		if (envbuf->data[i] == '\0')
			out[n++] = '\n';
		else
			out[n++] = envbuf->data[i];
	}

	if (n > 0 && out[n - 1] != '\n' && n < out_sz - 1)
		out[n++] = '\n';

	out[n] = '\0';
	if (out_len)
		*out_len = n;

	free(envbuf);
	return out;
}

static void env_list_handler(enum httpd_uri_handler_status status,
		struct httpd_request *request,
		struct httpd_response *response)
{
	char *out;
	size_t out_len = 0;

	if (status == HTTP_CB_CLOSED) {
		failsafe_env_free_session(status, response);
		return;
	}

	if (status != HTTP_CB_NEW)
		return;

	if (!request || request->method != HTTP_GET) {
		failsafe_http_reply_text(response, 405, "method");
		return;
	}

	out = failsafe_env_export_text(&out_len);
	if (!out) {
		failsafe_http_reply_text(response, 500, "export failed");
		return;
	}

	response->status = HTTP_RESP_STD;
	response->data = out;
	response->size = out_len;
	response->info.code = 200;
	response->info.connection_close = 1;
	response->info.content_type = "text/plain";
	response->session_data = out;
}

static void env_set_handler(enum httpd_uri_handler_status status,
		struct httpd_request *request,
		struct httpd_response *response)
{
	char *name = NULL, *value = NULL, *current_value = NULL;
	bool changed = false;
	int ret;

	if (status != HTTP_CB_NEW)
		return;

	if (!request || request->method != HTTP_POST) {
		failsafe_http_reply_text(response, 405, "method");
		return;
	}

	if (env_write_blocked(response))
		return;

	ret = failsafe_env_get_form_value(request, "name", &name,
		ENV_NAME_MAX_LEN, false);
	if (ret) {
		failsafe_http_reply_text(response, 400, "bad name");
		return;
	}

	ret = failsafe_env_get_form_value(request, "value", &value,
		ENV_SIZE - 1, true);
	if (ret) {
		free(name);
		failsafe_http_reply_text(response, 400, "bad value");
		return;
	}

	if (!env_text_ok(name, 1) || !env_text_ok(value, 0)) {
		free(name);
		free(value);
		failsafe_http_reply_text(response, 400, "bad name/value");
		return;
	}

	current_value = getenv(name);
	ret = 0;
	if (!current_value || strcmp(current_value, value)) {
		ret = setenv(name, value);
		changed = !ret;
	}

	if (changed)
		ret = saveenv();

	free(name);
	free(value);

	if (!ret)
		failsafe_http_reply_text(response, 200, "ok");
	else
		failsafe_http_reply_text(response, 500, "save failed");
}

static void env_unset_handler(enum httpd_uri_handler_status status,
		struct httpd_request *request,
		struct httpd_response *response)
{
	char *name = NULL;
	int ret;

	if (status != HTTP_CB_NEW)
		return;

	if (!request || request->method != HTTP_POST) {
		failsafe_http_reply_text(response, 405, "method");
		return;
	}

	if (env_write_blocked(response))
		return;

	ret = failsafe_env_get_form_value(request, "name", &name,
		ENV_NAME_MAX_LEN, false);
	if (ret) {
		failsafe_http_reply_text(response, 400, "bad name");
		return;
	}

	ret = setenv(name, NULL);
	if (!ret)
		ret = saveenv();

	free(name);

	if (ret) {
		failsafe_http_reply_text(response, 500, "save failed");
		return;
	}

	failsafe_http_reply_text(response, 200, "ok");
}

static void env_reset_all_handler(enum httpd_uri_handler_status status,
		struct httpd_request *request,
		struct httpd_response *response)
{
	if (status != HTTP_CB_NEW)
		return;

	if (!request || request->method != HTTP_POST) {
		failsafe_http_reply_text(response, 405, "method");
		return;
	}

	/* 厂商内置默认环境只有 bootargs 等寥寥几项：重置会丢掉 MAC、序列号、
	 * 证书和 bootcmd，设备将无法正常启动。本机不提供。 */
	failsafe_http_reply_text(response, 500,
		"已禁用：本机没有出厂默认环境，重置会删掉 MAC/序列号/启动脚本；"
		"请用 env 分区备份做恢复 / reset disabled");
}

static void env_reset_single_handler(enum httpd_uri_handler_status status,
		struct httpd_request *request,
		struct httpd_response *response)
{
    char *name, *current_value, *default_value;
    bool changed = false;
	int ret;

	if (status != HTTP_CB_NEW)
		return;

	if (!request || request->method != HTTP_POST) {
		failsafe_http_reply_text(response, 405, "method");
		return;
	}

	if (env_write_blocked(response))
		return;

	ret = failsafe_env_get_form_value(request, "name", &name,
		ENV_NAME_MAX_LEN, false);
	if (ret) {
		failsafe_http_reply_text(response, 400, "bad name");
		return;
	}

	default_value = getenv_default(name);
	if (!default_value) {
		failsafe_http_reply_text(response, 406, "no default value");
		free(name);
		return;
	}

	current_value = getenv(name);
	if (!current_value || strcmp(current_value, default_value))
		if (!setenv(name, default_value))
			changed = true;

    if (changed)
        ret = saveenv();
	else
		ret = 0;

	free(name);

	if (!ret)
        failsafe_http_reply_text(response, 200, "ok");
    else
		failsafe_http_reply_text(response, 500, "save failed");
}

static void env_restore_handler(enum httpd_uri_handler_status status,
		struct httpd_request *request,
		struct httpd_response *response)
{
	struct httpd_form_value *envfile;
	int changed;

	if (status != HTTP_CB_NEW)
		return;

	if (!request || request->method != HTTP_POST) {
		failsafe_http_reply_text(response, 405, "method");
		return;
	}

	if (env_write_blocked(response))
		return;

	envfile = httpd_request_find_value(request, "envfile");
	if (!envfile || !envfile->data) {
		failsafe_http_reply_text(response, 400, "bad file");
		return;
	}

	changed = ubkk_env_restore(envfile->data, envfile->size);
	if (changed == -1) {
		failsafe_http_reply_text(response, 400,
			"不是本机 env 分区备份（256KiB，CRC 校验失败）/ not an env backup");
		return;
	}

	printf("[uBootKit] env restore: %d variable(s) changed\n", changed);
	if (changed < 0 || (changed > 0 && saveenv()))
		failsafe_http_reply_text(response, 500, "restore failed");
	else
		failsafe_http_reply_text(response, 200, "ok");
}

void env_register_uri_handlers(struct httpd_instance *inst)
{
	httpd_register_uri_handler(inst, "/env/list", &env_list_handler, NULL);
	httpd_register_uri_handler(inst, "/env/set", &env_set_handler, NULL);
	httpd_register_uri_handler(inst, "/env/unset", &env_unset_handler, NULL);
	httpd_register_uri_handler(inst, "/env/reset/all", &env_reset_all_handler, NULL);
	httpd_register_uri_handler(inst, "/env/reset/single", &env_reset_single_handler, NULL);
	httpd_register_uri_handler(inst, "/env/restore", &env_restore_handler, NULL);
}

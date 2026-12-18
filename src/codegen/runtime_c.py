"""Shared C11 runtime library linked by both C11Backend and NasmX8664Emitter."""

from __future__ import annotations

CORE_RUNTIME_HEADER = """\
#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <pthread.h>
#include <unistd.h>
#include <sys/types.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <netdb.h>
#include <math.h>
#include <ctype.h>
#include <time.h>
#include <sys/time.h>
#include <sys/stat.h>
#include <dirent.h>
#include <regex.h>

typedef struct {
    int64_t rc;
    int64_t kind;
    void (*drop_fn)(void* payload);
    int64_t _pad;
} CoreArcHeader;

typedef struct {
    int64_t count;
    int64_t* fields;
    uint64_t arc_mask;
} CoreObj;

typedef struct {
    int64_t tag;
    int64_t count;
    int64_t* fields;
    uint64_t arc_mask;
} CoreEnum;

typedef struct {
    const char* ptr;
    int64_t len;
    int64_t owns_buf;
} CoreText;

typedef struct {
    int64_t* data;
    int64_t len;
    int64_t cap;
    int64_t elem_is_arc;
} CoreList;

typedef struct {
    int64_t* data;
    int64_t len;
    int64_t elem_is_arc;
} CoreArray;

typedef struct {
    int64_t key;
    int64_t val;
    bool used;
} CoreMapEntry;

typedef struct {
    CoreMapEntry* entries;
    int64_t len;
    int64_t cap;
    int64_t key_is_text;
    int64_t key_is_arc;
    int64_t val_is_arc;
} CoreMap;

typedef struct {
    int64_t kind; /* 0=null, 1=bool, 2=num, 3=str, 4=arr, 5=obj */
    int64_t bool_val;
    double num_val;
    CoreText* str_val;
    CoreList* arr_val;
    CoreMap* obj_val;
} CoreJson;

typedef struct {
    pthread_mutex_t mu;
    int64_t val;
    int64_t val_is_arc;
} CoreMutex;

typedef struct {
    pthread_mutex_t mu;
    pthread_cond_t cv;
    int64_t* buf;
    int64_t head;
    int64_t tail;
    int64_t len;
    int64_t cap;
    int64_t closed;
    int64_t elem_is_arc;
} CoreChannel;

typedef int64_t (*CoreClosureFn)(int64_t* env, int64_t* args);

typedef struct {
    CoreClosureFn fn_ptr;
    int64_t* env;
    int64_t env_count;
    uint64_t env_arc_mask;
} CoreClosure;

typedef struct {
    void* data;
    const void** vtable;
    int64_t data_is_arc;
} CoreDyn;

typedef struct {
    pthread_t thread;
    pthread_mutex_t mu;
    void* (*runner)(void*);
    void* arg;
    int64_t result;
    int64_t res_is_arc;
    int64_t joined;
} CoreTask;

static inline int64_t core_f64_to_bits(double v) {
    int64_t bits;
    memcpy(&bits, &v, sizeof(bits));
    return bits;
}

static inline double core_bits_to_f64(int64_t bits) {
    double v;
    memcpy(&v, &bits, sizeof(v));
    return v;
}

void core_rt_panic(const char* msg);
void* core_rt_calloc(int64_t count, int64_t elem_size);
void core_rt_retain(void* ptr);
void core_rt_release(void* ptr);
int64_t core_rt_mem_live_objects(void);

CoreDyn* core_rt_dyn_new(void* data, const void** vtable, int64_t data_is_arc);
void* core_rt_dyn_data(CoreDyn* d);
const void** core_rt_dyn_vtable(CoreDyn* d);

CoreTask* core_rt_task_spawn(void* (*runner)(void*), void* arg, int64_t res_is_arc);
int64_t core_rt_task_await(CoreTask* t);

int64_t core_rt_checked_add(int64_t a, int64_t b);
int64_t core_rt_checked_sub(int64_t a, int64_t b);
int64_t core_rt_checked_mul(int64_t a, int64_t b);
int64_t core_rt_checked_div(int64_t a, int64_t b);
int64_t core_rt_checked_mod(int64_t a, int64_t b);
double core_rt_checked_fdiv(double a, double b);

CoreText* core_rt_text_lit(const char* s, int64_t len);
CoreText* core_rt_text_concat(CoreText* a, CoreText* b);
int64_t core_rt_text_eq(CoreText* a, CoreText* b);
int64_t core_rt_text_len(CoreText* t);
CoreText* core_rt_text_index(CoreText* t, int64_t idx);
int64_t core_rt_text_contains(CoreText* haystack, CoreText* needle);
CoreText* core_rt_text_slice(CoreText* t, int64_t start, int64_t end);

void core_rt_write_text(CoreText* t);
void core_rt_write_i64(int64_t v);
void core_rt_write_u64(uint64_t v);
void core_rt_write_f64(double v);
void core_rt_write_truth(int64_t b);

int64_t core_rt_text_to_i64(CoreText* t);
double core_rt_text_to_f64(CoreText* t);
CoreText* core_rt_i64_to_text(int64_t v);
CoreText* core_rt_f64_to_text(double v);
CoreText* core_rt_truth_to_text(int64_t b);

CoreList* core_rt_list_new(int64_t initial_cap);
CoreList* core_rt_list_new_arc(int64_t initial_cap, int64_t elem_is_arc);
void core_rt_list_push(CoreList* lst, int64_t val);
int64_t core_rt_list_pop(CoreList* lst);
int64_t core_rt_list_get(CoreList* lst, int64_t idx, int64_t checked);
void core_rt_list_set(CoreList* lst, int64_t idx, int64_t val, int64_t checked);
int64_t core_rt_list_len(CoreList* lst);

CoreArray* core_rt_array_new(int64_t fixed_len);
CoreArray* core_rt_array_new_arc(int64_t fixed_len, int64_t elem_is_arc);
int64_t core_rt_array_get(CoreArray* arr, int64_t idx, int64_t checked);
void core_rt_array_set(CoreArray* arr, int64_t idx, int64_t val, int64_t checked);
int64_t core_rt_array_len(CoreArray* arr);

CoreMap* core_rt_map_new(int64_t key_is_text);
CoreMap* core_rt_map_new_arc(int64_t key_is_text, int64_t key_is_arc, int64_t val_is_arc);
void core_rt_map_set(CoreMap* m, int64_t key, int64_t val);
int64_t core_rt_map_get(CoreMap* m, int64_t key);
int64_t core_rt_map_has(CoreMap* m, int64_t key);
int64_t core_rt_map_remove(CoreMap* m, int64_t key);
int64_t core_rt_map_len(CoreMap* m);

CoreText* core_rt_input_readline(CoreText* prompt);
CoreText* core_rt_input_read_all(void);
char* core_rt_text_to_cstring(CoreText* t);
CoreText* core_rt_cstring_to_text(const char* s);

CoreText* core_rt_file_read(CoreText* path);
int64_t core_rt_file_write(CoreText* path, CoreText* content);
int64_t core_rt_file_append(CoreText* path, CoreText* content);
int64_t core_rt_file_exists(CoreText* path);
int64_t core_rt_file_delete(CoreText* path);
CoreList* core_rt_file_read_bytes(CoreText* path);
int64_t core_rt_file_write_bytes(CoreText* path, CoreList* bytes);

int64_t core_rt_net_tcp_listen(CoreText* host, int64_t port);
int64_t core_rt_net_local_port(int64_t server_fd);
int64_t core_rt_net_tcp_accept(int64_t server_fd);
int64_t core_rt_net_tcp_connect(CoreText* host, int64_t port);
int64_t core_rt_net_send(int64_t fd, CoreText* data);
CoreText* core_rt_net_receive(int64_t fd, int64_t max_bytes);
void core_rt_net_close(int64_t fd);
CoreText* core_rt_net_http_get(CoreText* host, int64_t port, CoreText* path);
CoreEnum* core_rt_net_https_get(CoreText* url);

int64_t core_rt_spawn_worker(void* (*fn)(void*), void* arg);
void core_rt_join_worker(int64_t handle);

CoreObj* core_rt_obj_new(int64_t count);
CoreObj* core_rt_obj_new_arc(int64_t count, uint64_t arc_mask);
int64_t core_rt_obj_get(CoreObj* o, int64_t idx);
void core_rt_obj_set(CoreObj* o, int64_t idx, int64_t val);

CoreEnum* core_rt_enum_new(int64_t tag, int64_t count);
CoreEnum* core_rt_enum_new_arc(int64_t tag, int64_t count, uint64_t arc_mask);
int64_t core_rt_enum_tag(CoreEnum* e);
int64_t core_rt_enum_get(CoreEnum* e, int64_t idx);
void core_rt_enum_set(CoreEnum* e, int64_t idx, int64_t val);
int64_t core_rt_option_unwrap(CoreEnum* opt);
int64_t core_rt_result_unwrap(CoreEnum* res);
int64_t core_rt_result_unwrap_err(CoreEnum* res);

double core_rt_math_pi(void);
double core_rt_math_sqrt(double x);
double core_rt_math_pow(double a, double b);
double core_rt_math_abs(double x);
int64_t core_rt_math_abs_i64(int64_t x);
double core_rt_math_floor(double x);
double core_rt_math_ceil(double x);
double core_rt_math_round(double x);
double core_rt_math_sin(double x);
double core_rt_math_cos(double x);
double core_rt_math_tan(double x);
double core_rt_math_log(double x);
double core_rt_math_min(double a, double b);
double core_rt_math_max(double a, double b);
double core_rt_math_clamp(double x, double lo, double hi);
int64_t core_rt_math_min_i64(int64_t a, int64_t b);
int64_t core_rt_math_max_i64(int64_t a, int64_t b);

CoreText* core_rt_text_trim(CoreText* t);
CoreText* core_rt_text_upper(CoreText* t);
CoreText* core_rt_text_lower(CoreText* t);
CoreText* core_rt_text_replace(CoreText* s, CoreText* old_s, CoreText* new_s);
int64_t core_rt_text_starts_with(CoreText* s, CoreText* p);
int64_t core_rt_text_ends_with(CoreText* s, CoreText* suf);
int64_t core_rt_text_find(CoreText* s, CoreText* sub);
CoreList* core_rt_text_split(CoreText* s, CoreText* sep);
CoreText* core_rt_text_join(CoreList* items, CoreText* sep);

int64_t core_rt_list_contains(CoreList* lst, int64_t val, int64_t is_text);
void core_rt_list_reverse(CoreList* lst);
void core_rt_list_sort(CoreList* lst, int64_t elem_kind);
int64_t core_rt_list_remove_at(CoreList* lst, int64_t idx, int64_t checked);
void core_rt_list_clear(CoreList* lst);
CoreList* core_rt_map_keys(CoreMap* m);
void core_rt_map_clear(CoreMap* m);

CoreEnum* core_rt_json_parse_object(CoreText* raw);
CoreText* core_rt_json_stringify_map(CoreMap* m);
CoreEnum* core_rt_json_get(CoreText* raw, CoreText* key);

int64_t core_rt_time_now_ms(void);
void core_rt_time_sleep_ms(int64_t ms);

void core_rt_random_seed(int64_t seed);
int64_t core_rt_random_int(int64_t lo, int64_t hi);
double core_rt_random_float(void);

void core_rt_set_args(int argc, char** argv);
CoreList* core_rt_sys_args(void);
CoreEnum* core_rt_sys_env(CoreText* name);
void core_rt_sys_exit(int64_t code);
int64_t core_rt_sys_exec(CoreText* cmd);
CoreEnum* core_rt_sys_exec_output(CoreText* cmd);
int64_t core_rt_sys_exec_replace(CoreText* prog, CoreList* args);

int64_t core_rt_dir_exists(CoreText* path);
int64_t core_rt_dir_create(CoreText* path);
CoreList* core_rt_dir_list(CoreText* path);
int64_t core_rt_dir_is_dir(CoreText* path);
CoreList* core_rt_dir_walk(CoreText* path);

void core_rt_assert(int64_t cond, CoreText* msg);
int64_t core_rt_test_index(void);

CoreEnum* core_rt_json_parse(CoreText* raw);
CoreJson* core_rt_json_null(void);
CoreJson* core_rt_json_from_truth(int64_t b);
CoreJson* core_rt_json_from_box(int64_t v);
CoreJson* core_rt_json_from_f64(double v);
CoreJson* core_rt_json_from_text(CoreText* t);
CoreJson* core_rt_json_empty_object(void);
CoreJson* core_rt_json_empty_array(void);
int64_t core_rt_json_kind(CoreJson* j);
int64_t core_rt_json_as_truth(CoreJson* j);
int64_t core_rt_json_as_box(CoreJson* j);
double core_rt_json_as_f64(CoreJson* j);
CoreText* core_rt_json_as_text(CoreJson* j);
int64_t core_rt_json_len(CoreJson* j);
CoreEnum* core_rt_json_obj_get(CoreJson* j, CoreText* key);
CoreEnum* core_rt_json_arr_at(CoreJson* j, int64_t idx);
CoreList* core_rt_json_keys(CoreJson* j);
void core_rt_json_obj_set(CoreJson* j, CoreText* key, CoreJson* val);
void core_rt_json_arr_push(CoreJson* j, CoreJson* val);
CoreText* core_rt_json_stringify(CoreJson* j);

CoreEnum* core_rt_regex_is_match(CoreText* pat, CoreText* text);
CoreEnum* core_rt_regex_find(CoreText* pat, CoreText* text);
CoreEnum* core_rt_regex_find_all(CoreText* pat, CoreText* text);
CoreEnum* core_rt_regex_replace(CoreText* pat, CoreText* text, CoreText* repl);

CoreMutex* core_rt_mutex_new(int64_t init_val, int64_t val_is_arc);
int64_t core_rt_mutex_get(CoreMutex* m);
void core_rt_mutex_set(CoreMutex* m, int64_t val);
void core_rt_mutex_lock(CoreMutex* m);
void core_rt_mutex_unlock(CoreMutex* m);
int64_t core_rt_mutex_get_unlocked(CoreMutex* m);
void core_rt_mutex_set_unlocked(CoreMutex* m, int64_t val);

CoreChannel* core_rt_chan_new(int64_t elem_is_arc);
void core_rt_chan_send(CoreChannel* ch, int64_t val);
CoreEnum* core_rt_chan_recv(CoreChannel* ch);
CoreEnum* core_rt_chan_try_recv(CoreChannel* ch);
void core_rt_chan_close(CoreChannel* ch);
int64_t core_rt_chan_len(CoreChannel* ch);

CoreClosure* core_rt_closure_new(CoreClosureFn fn_ptr, int64_t env_count, uint64_t env_arc_mask);
void core_rt_closure_set_env(CoreClosure* c, int64_t idx, int64_t val);
int64_t core_rt_closure_call0(CoreClosure* c);
int64_t core_rt_closure_call1(CoreClosure* c, int64_t a0);
int64_t core_rt_closure_call2(CoreClosure* c, int64_t a0, int64_t a1);
int64_t core_rt_closure_call3(CoreClosure* c, int64_t a0, int64_t a1, int64_t a2);
int64_t core_rt_closure_call4(CoreClosure* c, int64_t a0, int64_t a1, int64_t a2, int64_t a3);
int64_t core_rt_closure_call5(CoreClosure* c, int64_t a0, int64_t a1, int64_t a2, int64_t a3, int64_t a4);
"""

CORE_RUNTIME_SOURCE = """\
void core_rt_panic(const char* msg) {
    fprintf(stderr, "CORE runtime panic: %s\\n", msg ? msg : "unknown error");
    fflush(stderr);
    exit(1);
}

void* core_rt_calloc(int64_t count, int64_t elem_size) {
    if (count < 0 || elem_size <= 0) {
        core_rt_panic("invalid allocation size");
    }
    size_t n = (size_t)(count == 0 ? 1 : count);
    void* p = calloc(n, (size_t)elem_size);
    if (!p) core_rt_panic("out of memory");
    return p;
}

int64_t core_rt_checked_add(int64_t a, int64_t b) {
    int64_t res;
    if (__builtin_add_overflow(a, b, &res)) {
        core_rt_panic("integer overflow in addition");
    }
    return res;
}

int64_t core_rt_checked_sub(int64_t a, int64_t b) {
    int64_t res;
    if (__builtin_sub_overflow(a, b, &res)) {
        core_rt_panic("integer overflow in subtraction");
    }
    return res;
}

int64_t core_rt_checked_mul(int64_t a, int64_t b) {
    int64_t res;
    if (__builtin_mul_overflow(a, b, &res)) {
        core_rt_panic("integer overflow in multiplication");
    }
    return res;
}

int64_t core_rt_checked_div(int64_t a, int64_t b) {
    if (b == 0) core_rt_panic("division by zero");
    if (a == INT64_MIN && b == -1) core_rt_panic("integer overflow in division");
    return a / b;
}

int64_t core_rt_checked_mod(int64_t a, int64_t b) {
    if (b == 0) core_rt_panic("modulo by zero");
    if (a == INT64_MIN && b == -1) core_rt_panic("integer overflow in modulo");
    return a % b;
}

double core_rt_checked_fdiv(double a, double b) {
    if (b == 0.0) core_rt_panic("float division by zero");
    return a / b;
}

static int64_t core_arc_live_count = 0;

static void* core_arc_alloc(size_t payload_size, int64_t kind, void (*drop_fn)(void*)) {
    CoreArcHeader* h = (CoreArcHeader*)calloc(1, sizeof(CoreArcHeader) + payload_size);
    if (!h) core_rt_panic("out of memory");
    h->rc = 1;
    h->kind = kind;
    h->drop_fn = drop_fn;
    __atomic_add_fetch(&core_arc_live_count, 1, __ATOMIC_RELAXED);
    return (void*)(h + 1);
}

void core_rt_retain(void* ptr) {
    if (!ptr) return;
    CoreArcHeader* h = ((CoreArcHeader*)ptr) - 1;
    if (h->rc > 0) {
        __atomic_add_fetch(&h->rc, 1, __ATOMIC_RELAXED);
    }
}

void core_rt_release(void* ptr) {
    if (!ptr) return;
    CoreArcHeader* h = ((CoreArcHeader*)ptr) - 1;
    if (h->rc < 0) return;
    if (__atomic_sub_fetch(&h->rc, 1, __ATOMIC_ACQ_REL) == 0) {
        if (h->drop_fn) h->drop_fn(ptr);
        __atomic_sub_fetch(&core_arc_live_count, 1, __ATOMIC_RELAXED);
        free(h);
    }
}

int64_t core_rt_mem_live_objects(void) {
    return __atomic_load_n(&core_arc_live_count, __ATOMIC_ACQUIRE);
}

static void core_text_drop(void* p) {
    CoreText* t = (CoreText*)p;
    if (t->owns_buf && t->ptr) {
        free((void*)t->ptr);
    }
}

static CoreText* core_rt_text_alloc(const char* buf, int64_t len) {
    CoreText* t = (CoreText*)core_arc_alloc(sizeof(CoreText), 1, core_text_drop);
    t->ptr = buf;
    t->len = len;
    t->owns_buf = 1;
    return t;
}

CoreText* core_rt_text_lit(const char* s, int64_t len) {
    CoreText* t = (CoreText*)core_arc_alloc(sizeof(CoreText), 1, core_text_drop);
    t->ptr = s;
    t->len = len;
    t->owns_buf = 0;
    return t;
}

CoreText* core_rt_text_concat(CoreText* a, CoreText* b) {
    int64_t total = a->len + b->len;
    char* buf = (char*)malloc((size_t)total + 1);
    if (!buf) core_rt_panic("out of memory");
    if (a->len > 0) memcpy(buf, a->ptr, (size_t)a->len);
    if (b->len > 0) memcpy(buf + a->len, b->ptr, (size_t)b->len);
    buf[total] = '\\0';
    return core_rt_text_alloc(buf, total);
}

int64_t core_rt_text_eq(CoreText* a, CoreText* b) {
    if (a == b) return 1;
    if (!a || !b || a->len != b->len) return 0;
    if (a->len == 0) return 1;
    return memcmp(a->ptr, b->ptr, (size_t)a->len) == 0 ? 1 : 0;
}

int64_t core_rt_text_len(CoreText* t) {
    return t ? t->len : 0;
}

CoreText* core_rt_text_index(CoreText* t, int64_t idx) {
    if (!t || idx < 0 || idx >= t->len) {
        core_rt_panic("index out of bounds");
    }
    char* buf = (char*)malloc(2);
    if (!buf) core_rt_panic("out of memory");
    buf[0] = t->ptr[idx];
    buf[1] = '\\0';
    return core_rt_text_alloc(buf, 1);
}

int64_t core_rt_text_contains(CoreText* haystack, CoreText* needle) {
    if (!haystack || !needle) return 0;
    if (needle->len == 0) return 1;
    if (needle->len > haystack->len) return 0;
    for (int64_t i = 0; i <= haystack->len - needle->len; i++) {
        if (memcmp(haystack->ptr + i, needle->ptr, (size_t)needle->len) == 0) {
            return 1;
        }
    }
    return 0;
}

CoreText* core_rt_text_slice(CoreText* t, int64_t start, int64_t end) {
    if (!t || start < 0 || end < start || end > t->len) {
        core_rt_panic("slice index out of bounds");
    }
    int64_t n = end - start;
    char* buf = (char*)malloc((size_t)n + 1);
    if (!buf) core_rt_panic("out of memory");
    if (n > 0) memcpy(buf, t->ptr + start, (size_t)n);
    buf[n] = '\\0';
    return core_rt_text_alloc(buf, n);
}

void core_rt_write_text(CoreText* t) {
    if (t && t->len > 0) fwrite(t->ptr, 1, (size_t)t->len, stdout);
    putchar('\\n');
    fflush(stdout);
}

void core_rt_write_i64(int64_t v) {
    printf("%lld\\n", (long long)v);
    fflush(stdout);
}

void core_rt_write_u64(uint64_t v) {
    printf("%llu\\n", (unsigned long long)v);
    fflush(stdout);
}

void core_rt_write_f64(double v) {
    printf("%.15g\\n", v);
    fflush(stdout);
}

void core_rt_write_truth(int64_t b) {
    puts(b ? "True" : "False");
    fflush(stdout);
}

int64_t core_rt_text_to_i64(CoreText* t) {
    if (!t || t->len == 0) core_rt_panic("cannot convert empty Text to Box");
    char* endp = NULL;
    errno = 0;
    long long val = strtoll(t->ptr, &endp, 10);
    if (errno != 0 || endp == t->ptr || *endp != '\\0') {
        core_rt_panic("invalid integer format in Convert.ToBox");
    }
    return (int64_t)val;
}

double core_rt_text_to_f64(CoreText* t) {
    if (!t || t->len == 0) core_rt_panic("cannot convert empty Text to Float");
    char* endp = NULL;
    errno = 0;
    double val = strtod(t->ptr, &endp);
    if (errno != 0 || endp == t->ptr || *endp != '\\0') {
        core_rt_panic("invalid float format in Convert.ToFloat");
    }
    return val;
}

CoreText* core_rt_i64_to_text(int64_t v) {
    char tmp[32];
    int n = snprintf(tmp, sizeof(tmp), "%lld", (long long)v);
    char* buf = (char*)malloc((size_t)n + 1);
    if (!buf) core_rt_panic("out of memory");
    memcpy(buf, tmp, (size_t)n + 1);
    return core_rt_text_alloc(buf, (int64_t)n);
}

CoreText* core_rt_f64_to_text(double v) {
    char tmp[64];
    int n = snprintf(tmp, sizeof(tmp), "%.15g", v);
    char* buf = (char*)malloc((size_t)n + 1);
    if (!buf) core_rt_panic("out of memory");
    memcpy(buf, tmp, (size_t)n + 1);
    return core_rt_text_alloc(buf, (int64_t)n);
}

CoreText* core_rt_truth_to_text(int64_t b) {
    const char* s = b ? "True" : "False";
    int64_t n = b ? 4 : 5;
    char* buf = (char*)malloc((size_t)n + 1);
    if (!buf) core_rt_panic("out of memory");
    memcpy(buf, s, (size_t)n + 1);
    return core_rt_text_alloc(buf, n);
}

static void core_list_drop(void* p) {
    CoreList* lst = (CoreList*)p;
    if (lst->elem_is_arc && lst->data) {
        for (int64_t i = 0; i < lst->len; i++) {
            core_rt_release((void*)(uintptr_t)lst->data[i]);
        }
    }
    free(lst->data);
}

static void core_list_push_owned(CoreList* lst, int64_t val) {
    if (lst->len >= lst->cap) {
        int64_t new_cap = lst->cap * 2;
        int64_t* new_data = (int64_t*)realloc(lst->data, (size_t)new_cap * sizeof(int64_t));
        if (!new_data) core_rt_panic("out of memory");
        lst->data = new_data;
        lst->cap = new_cap;
    }
    lst->data[lst->len++] = val;
}

CoreList* core_rt_list_new_arc(int64_t initial_cap, int64_t elem_is_arc) {
    CoreList* lst = (CoreList*)core_arc_alloc(sizeof(CoreList), 2, core_list_drop);
    int64_t cap = initial_cap < 8 ? 8 : initial_cap;
    lst->data = (int64_t*)calloc((size_t)cap, sizeof(int64_t));
    if (!lst->data) core_rt_panic("out of memory");
    lst->len = 0;
    lst->cap = cap;
    lst->elem_is_arc = elem_is_arc;
    return lst;
}

CoreList* core_rt_list_new(int64_t initial_cap) {
    return core_rt_list_new_arc(initial_cap, 0);
}

void core_rt_list_push(CoreList* lst, int64_t val) {
    if (lst->elem_is_arc) core_rt_retain((void*)(uintptr_t)val);
    core_list_push_owned(lst, val);
}

int64_t core_rt_list_pop(CoreList* lst) {
    if (!lst || lst->len <= 0) core_rt_panic("cannot Pop from empty List");
    return lst->data[--lst->len];
}

int64_t core_rt_list_get(CoreList* lst, int64_t idx, int64_t checked) {
    if (checked && (!lst || idx < 0 || idx >= lst->len)) {
        core_rt_panic("List index out of bounds");
    }
    return lst->data[idx];
}

void core_rt_list_set(CoreList* lst, int64_t idx, int64_t val, int64_t checked) {
    if (checked && (!lst || idx < 0 || idx >= lst->len)) {
        core_rt_panic("List index out of bounds");
    }
    if (lst->elem_is_arc) {
        core_rt_retain((void*)(uintptr_t)val);
        core_rt_release((void*)(uintptr_t)lst->data[idx]);
    }
    lst->data[idx] = val;
}

int64_t core_rt_list_len(CoreList* lst) {
    return lst ? lst->len : 0;
}

static void core_array_drop(void* p) {
    CoreArray* arr = (CoreArray*)p;
    if (arr->elem_is_arc && arr->data) {
        for (int64_t i = 0; i < arr->len; i++) {
            core_rt_release((void*)(uintptr_t)arr->data[i]);
        }
    }
    free(arr->data);
}

CoreArray* core_rt_array_new_arc(int64_t fixed_len, int64_t elem_is_arc) {
    if (fixed_len <= 0) core_rt_panic("Array length must be positive");
    CoreArray* arr = (CoreArray*)core_arc_alloc(sizeof(CoreArray), 3, core_array_drop);
    arr->data = (int64_t*)calloc((size_t)fixed_len, sizeof(int64_t));
    if (!arr->data) core_rt_panic("out of memory");
    arr->len = fixed_len;
    arr->elem_is_arc = elem_is_arc;
    return arr;
}

CoreArray* core_rt_array_new(int64_t fixed_len) {
    return core_rt_array_new_arc(fixed_len, 0);
}

int64_t core_rt_array_get(CoreArray* arr, int64_t idx, int64_t checked) {
    if (checked && (!arr || idx < 0 || idx >= arr->len)) {
        core_rt_panic("Array index out of bounds");
    }
    return arr->data[idx];
}

void core_rt_array_set(CoreArray* arr, int64_t idx, int64_t val, int64_t checked) {
    if (checked && (!arr || idx < 0 || idx >= arr->len)) {
        core_rt_panic("Array index out of bounds");
    }
    if (arr->elem_is_arc) {
        core_rt_retain((void*)(uintptr_t)val);
        core_rt_release((void*)(uintptr_t)arr->data[idx]);
    }
    arr->data[idx] = val;
}

int64_t core_rt_array_len(CoreArray* arr) {
    return arr ? arr->len : 0;
}

static bool core_rt_map_key_eq(CoreMap* m, int64_t a, int64_t b) {
    if (m->key_is_text) {
        return core_rt_text_eq((CoreText*)(uintptr_t)a, (CoreText*)(uintptr_t)b) != 0;
    }
    return a == b;
}

static void core_map_drop(void* p) {
    CoreMap* m = (CoreMap*)p;
    if (m->entries) {
        for (int64_t i = 0; i < m->cap; i++) {
            if (m->entries[i].used) {
                if (m->key_is_arc) core_rt_release((void*)(uintptr_t)m->entries[i].key);
                if (m->val_is_arc) core_rt_release((void*)(uintptr_t)m->entries[i].val);
            }
        }
        free(m->entries);
    }
}

CoreMap* core_rt_map_new_arc(int64_t key_is_text, int64_t key_is_arc, int64_t val_is_arc) {
    CoreMap* m = (CoreMap*)core_arc_alloc(sizeof(CoreMap), 4, core_map_drop);
    m->cap = 16;
    m->len = 0;
    m->key_is_text = key_is_text;
    m->key_is_arc = key_is_arc;
    m->val_is_arc = val_is_arc;
    m->entries = (CoreMapEntry*)calloc((size_t)m->cap, sizeof(CoreMapEntry));
    if (!m->entries) core_rt_panic("out of memory");
    return m;
}

CoreMap* core_rt_map_new(int64_t key_is_text) {
    return core_rt_map_new_arc(key_is_text, key_is_text, 0);
}

void core_rt_map_set(CoreMap* m, int64_t key, int64_t val) {
    for (int64_t i = 0; i < m->cap; i++) {
        if (m->entries[i].used && core_rt_map_key_eq(m, m->entries[i].key, key)) {
            if (m->val_is_arc) {
                core_rt_retain((void*)(uintptr_t)val);
                core_rt_release((void*)(uintptr_t)m->entries[i].val);
            }
            m->entries[i].val = val;
            return;
        }
    }
    if (m->len >= m->cap) {
        int64_t old_cap = m->cap;
        int64_t new_cap = old_cap * 2;
        CoreMapEntry* next = (CoreMapEntry*)calloc((size_t)new_cap, sizeof(CoreMapEntry));
        if (!next) core_rt_panic("out of memory");
        memcpy(next, m->entries, (size_t)old_cap * sizeof(CoreMapEntry));
        free(m->entries);
        m->entries = next;
        m->cap = new_cap;
    }
    for (int64_t i = 0; i < m->cap; i++) {
        if (!m->entries[i].used) {
            if (m->key_is_arc) core_rt_retain((void*)(uintptr_t)key);
            if (m->val_is_arc) core_rt_retain((void*)(uintptr_t)val);
            m->entries[i].key = key;
            m->entries[i].val = val;
            m->entries[i].used = true;
            m->len++;
            return;
        }
    }
}

int64_t core_rt_map_get(CoreMap* m, int64_t key) {
    for (int64_t i = 0; i < m->cap; i++) {
        if (m->entries[i].used && core_rt_map_key_eq(m, m->entries[i].key, key)) {
            return m->entries[i].val;
        }
    }
    core_rt_panic("Map key not found");
    return 0;
}

int64_t core_rt_map_has(CoreMap* m, int64_t key) {
    for (int64_t i = 0; i < m->cap; i++) {
        if (m->entries[i].used && core_rt_map_key_eq(m, m->entries[i].key, key)) {
            return 1;
        }
    }
    return 0;
}

int64_t core_rt_map_remove(CoreMap* m, int64_t key) {
    for (int64_t i = 0; i < m->cap; i++) {
        if (m->entries[i].used && core_rt_map_key_eq(m, m->entries[i].key, key)) {
            if (m->key_is_arc) core_rt_release((void*)(uintptr_t)m->entries[i].key);
            if (m->val_is_arc) core_rt_release((void*)(uintptr_t)m->entries[i].val);
            m->entries[i].used = false;
            m->entries[i].key = 0;
            m->entries[i].val = 0;
            m->len--;
            return 1;
        }
    }
    return 0;
}

int64_t core_rt_map_len(CoreMap* m) {
    return m ? m->len : 0;
}

CoreText* core_rt_input_readline(CoreText* prompt) {
    if (prompt && prompt->len > 0) {
        fwrite(prompt->ptr, 1, (size_t)prompt->len, stdout);
        fflush(stdout);
    }
    size_t cap = 64;
    size_t len = 0;
    char* buf = (char*)malloc(cap);
    if (!buf) core_rt_panic("out of memory");
    int ch;
    while ((ch = fgetc(stdin)) != EOF) {
        if (ch == '\\n') break;
        if (len + 2 >= cap) {
            cap *= 2;
            char* nb = (char*)realloc(buf, cap);
            if (!nb) core_rt_panic("out of memory");
            buf = nb;
        }
        buf[len++] = (char)ch;
    }
    if (len > 0 && buf[len - 1] == '\\r') len--;
    buf[len] = '\\0';
    return core_rt_text_alloc(buf, (int64_t)len);
}

CoreText* core_rt_input_read_all(void) {
    size_t cap = 4096;
    size_t len = 0;
    char* buf = (char*)malloc(cap);
    if (!buf) core_rt_panic("out of memory");
    for (;;) {
        size_t n = fread(buf + len, 1, cap - len - 1, stdin);
        len += n;
        if (n == 0) break;
        if (len + 1 >= cap) {
            cap *= 2;
            char* nb = (char*)realloc(buf, cap);
            if (!nb) {
                free(buf);
                core_rt_panic("out of memory");
            }
            buf = nb;
        }
    }
    buf[len] = '\\0';
    return core_rt_text_alloc(buf, (int64_t)len);
}

char* core_rt_text_to_cstring(CoreText* t) {
    if (!t || !t->ptr) {
        char* empty = (char*)malloc(1);
        if (!empty) core_rt_panic("out of memory");
        empty[0] = '\\0';
        return empty;
    }
    char* copy = (char*)malloc((size_t)t->len + 1);
    if (!copy) core_rt_panic("out of memory");
    memcpy(copy, t->ptr, (size_t)t->len);
    copy[t->len] = '\\0';
    return copy;
}

CoreText* core_rt_cstring_to_text(const char* s) {
    if (!s) return core_rt_text_lit("", 0);
    int64_t n = (int64_t)strlen(s);
    char* copy = (char*)malloc((size_t)n + 1);
    if (!copy) core_rt_panic("out of memory");
    memcpy(copy, s, (size_t)n + 1);
    return core_rt_text_alloc(copy, n);
}

CoreText* core_rt_file_read(CoreText* path) {
    FILE* f = fopen(path->ptr, "rb");
    if (!f) core_rt_panic("File.Read failed to open file");
    if (fseek(f, 0, SEEK_END) != 0) {
        fclose(f);
        core_rt_panic("File.Read failed to seek file");
    }
    long sz = ftell(f);
    if (sz < 0) sz = 0;
    rewind(f);
    char* buf = (char*)malloc((size_t)sz + 1);
    if (!buf) {
        fclose(f);
        core_rt_panic("out of memory");
    }
    size_t rd = fread(buf, 1, (size_t)sz, f);
    fclose(f);
    buf[rd] = '\\0';
    return core_rt_text_alloc(buf, (int64_t)rd);
}

int64_t core_rt_file_write(CoreText* path, CoreText* content) {
    FILE* f = fopen(path->ptr, "wb");
    if (!f) return 0;
    if (content->len > 0) {
        size_t wr = fwrite(content->ptr, 1, (size_t)content->len, f);
        if (wr != (size_t)content->len) {
            fclose(f);
            return 0;
        }
    }
    fclose(f);
    return 1;
}

int64_t core_rt_file_append(CoreText* path, CoreText* content) {
    FILE* f = fopen(path->ptr, "ab");
    if (!f) return 0;
    if (content->len > 0) {
        size_t wr = fwrite(content->ptr, 1, (size_t)content->len, f);
        if (wr != (size_t)content->len) {
            fclose(f);
            return 0;
        }
    }
    fclose(f);
    return 1;
}

int64_t core_rt_file_exists(CoreText* path) {
    return access(path->ptr, F_OK) == 0 ? 1 : 0;
}

int64_t core_rt_file_delete(CoreText* path) {
    return remove(path->ptr) == 0 ? 1 : 0;
}

CoreList* core_rt_file_read_bytes(CoreText* path) {
    FILE* f = fopen(path->ptr, "rb");
    if (!f) core_rt_panic("File.ReadBytes failed to open file");
    if (fseek(f, 0, SEEK_END) != 0) {
        fclose(f);
        core_rt_panic("File.ReadBytes failed to seek file");
    }
    long sz = ftell(f);
    if (sz < 0) sz = 0;
    rewind(f);
    CoreList* out = core_rt_list_new_arc((int64_t)(sz > 8 ? sz : 8), 0);
    if (sz > 0) {
        unsigned char* buf = (unsigned char*)malloc((size_t)sz);
        if (!buf) {
            fclose(f);
            core_rt_panic("out of memory");
        }
        size_t rd = fread(buf, 1, (size_t)sz, f);
        for (size_t i = 0; i < rd; i++) {
            core_rt_list_push(out, (int64_t)buf[i]);
        }
        free(buf);
    }
    fclose(f);
    return out;
}

int64_t core_rt_file_write_bytes(CoreText* path, CoreList* bytes) {
    if (!path || !path->ptr || !bytes) return 0;
    FILE* f = fopen(path->ptr, "wb");
    if (!f) return 0;
    if (bytes->len > 0) {
        unsigned char* buf = (unsigned char*)malloc((size_t)bytes->len);
        if (!buf) {
            fclose(f);
            core_rt_panic("out of memory");
        }
        for (int64_t i = 0; i < bytes->len; i++) {
            buf[i] = (unsigned char)(bytes->data[i] & 0xFF);
        }
        size_t wr = fwrite(buf, 1, (size_t)bytes->len, f);
        free(buf);
        if (wr != (size_t)bytes->len) {
            fclose(f);
            return 0;
        }
    }
    fclose(f);
    return 1;
}

int64_t core_rt_net_tcp_listen(CoreText* host, int64_t port) {
    int fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) return -1;
    int opt = 1;
    setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &opt, sizeof(opt));
    struct sockaddr_in addr;
    memset(&addr, 0, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_port = htons((uint16_t)port);
    if (!host || host->len == 0 || strcmp(host->ptr, "0.0.0.0") == 0) {
        addr.sin_addr.s_addr = INADDR_ANY;
    } else if (inet_pton(AF_INET, host->ptr, &addr.sin_addr) <= 0) {
        addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    }
    if (bind(fd, (struct sockaddr*)&addr, sizeof(addr)) < 0) {
        close(fd);
        return -1;
    }
    if (listen(fd, 16) < 0) {
        close(fd);
        return -1;
    }
    return (int64_t)fd;
}

int64_t core_rt_net_local_port(int64_t server_fd) {
    struct sockaddr_in addr;
    socklen_t alen = sizeof(addr);
    if (getsockname((int)server_fd, (struct sockaddr*)&addr, &alen) < 0) return -1;
    return (int64_t)ntohs(addr.sin_port);
}

int64_t core_rt_net_tcp_accept(int64_t server_fd) {
    int cfd = accept((int)server_fd, NULL, NULL);
    return (int64_t)cfd;
}

int64_t core_rt_net_tcp_connect(CoreText* host, int64_t port) {
    char port_buf[16];
    snprintf(port_buf, sizeof(port_buf), "%lld", (long long)port);
    struct addrinfo hints;
    struct addrinfo* res = NULL;
    memset(&hints, 0, sizeof(hints));
    hints.ai_family = AF_UNSPEC;
    hints.ai_socktype = SOCK_STREAM;
    if (getaddrinfo(host->ptr, port_buf, &hints, &res) != 0 || !res) {
        return -1;
    }
    int fd = -1;
    for (struct addrinfo* p = res; p != NULL; p = p->ai_next) {
        fd = socket(p->ai_family, p->ai_socktype, p->ai_protocol);
        if (fd < 0) continue;
        if (connect(fd, p->ai_addr, p->ai_addrlen) == 0) break;
        close(fd);
        fd = -1;
    }
    freeaddrinfo(res);
    return (int64_t)fd;
}

int64_t core_rt_net_send(int64_t fd, CoreText* data) {
    int64_t sent_total = 0;
    while (sent_total < data->len) {
        ssize_t n = send((int)fd, data->ptr + sent_total, (size_t)(data->len - sent_total), 0);
        if (n <= 0) return sent_total > 0 ? sent_total : -1;
        sent_total += (int64_t)n;
    }
    return sent_total;
}

CoreText* core_rt_net_receive(int64_t fd, int64_t max_bytes) {
    int64_t cap = max_bytes <= 0 ? 1 : max_bytes;
    char* buf = (char*)malloc((size_t)cap + 1);
    if (!buf) core_rt_panic("out of memory");
    ssize_t n = recv((int)fd, buf, (size_t)cap, 0);
    if (n < 0) n = 0;
    buf[n] = '\\0';
    return core_rt_text_alloc(buf, (int64_t)n);
}

void core_rt_net_close(int64_t fd) {
    if (fd >= 0) close((int)fd);
}

CoreText* core_rt_net_http_get(CoreText* host, int64_t port, CoreText* path) {
    int64_t fd = core_rt_net_tcp_connect(host, port);
    if (fd < 0) core_rt_panic("Net.HttpGet connection failed");
    const char* p = (path && path->len > 0) ? path->ptr : "/";
    size_t req_cap = (size_t)(host->len + strlen(p) + 128);
    char* req = (char*)malloc(req_cap);
    if (!req) core_rt_panic("out of memory");
    int req_len = snprintf(
        req,
        req_cap,
        "GET %s HTTP/1.1\\r\\nHost: %s\\r\\nConnection: close\\r\\n\\r\\n",
        p,
        host->ptr
    );
    CoreText req_txt = { req, (int64_t)req_len };
    core_rt_net_send(fd, &req_txt);
    free(req);

    size_t resp_cap = 1024;
    size_t resp_len = 0;
    char* resp = (char*)malloc(resp_cap);
    if (!resp) core_rt_panic("out of memory");
    for (;;) {
        if (resp_len + 512 >= resp_cap) {
            resp_cap *= 2;
            char* nb = (char*)realloc(resp, resp_cap);
            if (!nb) core_rt_panic("out of memory");
            resp = nb;
        }
        ssize_t n = recv((int)fd, resp + resp_len, resp_cap - resp_len - 1, 0);
        if (n <= 0) break;
        resp_len += (size_t)n;
    }
    core_rt_net_close(fd);
    resp[resp_len] = '\\0';
    return core_rt_text_alloc(resp, (int64_t)resp_len);
}

int64_t core_rt_spawn_worker(void* (*fn)(void*), void* arg) {
    pthread_t* th = (pthread_t*)malloc(sizeof(pthread_t));
    if (!th) core_rt_panic("out of memory");
    if (pthread_create(th, NULL, fn, arg) != 0) {
        free(th);
        core_rt_panic("failed to spawn worker thread");
    }
    return (int64_t)(uintptr_t)th;
}

void core_rt_join_worker(int64_t handle) {
    pthread_t* th = (pthread_t*)(uintptr_t)handle;
    if (!th) return;
    pthread_join(*th, NULL);
    free(th);
}

/* --- Records & Tagged Enums (Choice / Option / Result) --- */

static void core_obj_drop(void* p) {
    CoreObj* o = (CoreObj*)p;
    if (o->fields) {
        for (int64_t i = 0; i < o->count && i < 64; i++) {
            if ((o->arc_mask >> i) & 1ULL) {
                core_rt_release((void*)(uintptr_t)o->fields[i]);
            }
        }
        free(o->fields);
    }
}

CoreObj* core_rt_obj_new_arc(int64_t count, uint64_t arc_mask) {
    CoreObj* o = (CoreObj*)core_arc_alloc(sizeof(CoreObj), 5, core_obj_drop);
    o->count = count;
    o->arc_mask = arc_mask;
    o->fields = count > 0 ? (int64_t*)calloc((size_t)count, sizeof(int64_t)) : NULL;
    if (count > 0 && !o->fields) core_rt_panic("out of memory");
    return o;
}

CoreObj* core_rt_obj_new(int64_t count) {
    return core_rt_obj_new_arc(count, 0);
}

int64_t core_rt_obj_get(CoreObj* o, int64_t idx) {
    if (!o || idx < 0 || idx >= o->count) core_rt_panic("record field index out of bounds");
    return o->fields[idx];
}

void core_rt_obj_set(CoreObj* o, int64_t idx, int64_t val) {
    if (!o || idx < 0 || idx >= o->count) core_rt_panic("record field index out of bounds");
    if (idx < 64 && ((o->arc_mask >> idx) & 1ULL)) {
        core_rt_retain((void*)(uintptr_t)val);
        core_rt_release((void*)(uintptr_t)o->fields[idx]);
    }
    o->fields[idx] = val;
}

static void core_enum_drop(void* p) {
    CoreEnum* e = (CoreEnum*)p;
    if (e->fields) {
        for (int64_t i = 0; i < e->count && i < 64; i++) {
            if ((e->arc_mask >> i) & 1ULL) {
                core_rt_release((void*)(uintptr_t)e->fields[i]);
            }
        }
        free(e->fields);
    }
}

CoreEnum* core_rt_enum_new_arc(int64_t tag, int64_t count, uint64_t arc_mask) {
    CoreEnum* e = (CoreEnum*)core_arc_alloc(sizeof(CoreEnum), 6, core_enum_drop);
    e->tag = tag;
    e->count = count;
    e->arc_mask = arc_mask;
    e->fields = count > 0 ? (int64_t*)calloc((size_t)count, sizeof(int64_t)) : NULL;
    if (count > 0 && !e->fields) core_rt_panic("out of memory");
    return e;
}

CoreEnum* core_rt_enum_new(int64_t tag, int64_t count) {
    return core_rt_enum_new_arc(tag, count, 0);
}

int64_t core_rt_enum_tag(CoreEnum* e) {
    if (!e) core_rt_panic("null enum");
    return e->tag;
}

int64_t core_rt_enum_get(CoreEnum* e, int64_t idx) {
    if (!e || idx < 0 || idx >= e->count) core_rt_panic("enum payload index out of bounds");
    return e->fields[idx];
}

void core_rt_enum_set(CoreEnum* e, int64_t idx, int64_t val) {
    if (!e || idx < 0 || idx >= e->count) core_rt_panic("enum payload index out of bounds");
    if (idx < 64 && ((e->arc_mask >> idx) & 1ULL)) {
        core_rt_retain((void*)(uintptr_t)val);
        core_rt_release((void*)(uintptr_t)e->fields[idx]);
    }
    e->fields[idx] = val;
}

int64_t core_rt_option_unwrap(CoreEnum* opt) {
    if (!opt || opt->tag == 0) core_rt_panic("Option.Unwrap called on None");
    return opt->fields[0];
}

int64_t core_rt_result_unwrap(CoreEnum* res) {
    if (!res || res->tag != 0) core_rt_panic("Result.Unwrap called on Err");
    return res->fields[0];
}

int64_t core_rt_result_unwrap_err(CoreEnum* res) {
    if (!res || res->tag != 1) core_rt_panic("Result.UnwrapErr called on Ok");
    return res->fields[0];
}

/* --- Math Stdlib --- */

double core_rt_math_pi(void) { return 3.14159265358979323846; }
double core_rt_math_sqrt(double x) { return sqrt(x); }
double core_rt_math_pow(double a, double b) { return pow(a, b); }
double core_rt_math_abs(double x) { return fabs(x); }
int64_t core_rt_math_abs_i64(int64_t x) { return x < 0 ? -x : x; }
double core_rt_math_floor(double x) { return floor(x); }
double core_rt_math_ceil(double x) { return ceil(x); }
double core_rt_math_round(double x) { return round(x); }
double core_rt_math_sin(double x) { return sin(x); }
double core_rt_math_cos(double x) { return cos(x); }
double core_rt_math_tan(double x) { return tan(x); }
double core_rt_math_log(double x) { return log(x); }
double core_rt_math_min(double a, double b) { return a < b ? a : b; }
double core_rt_math_max(double a, double b) { return a > b ? a : b; }
double core_rt_math_clamp(double x, double lo, double hi) { return x < lo ? lo : (x > hi ? hi : x); }
int64_t core_rt_math_min_i64(int64_t a, int64_t b) { return a < b ? a : b; }
int64_t core_rt_math_max_i64(int64_t a, int64_t b) { return a > b ? a : b; }

/* --- Expanded Text Stdlib --- */

CoreText* core_rt_text_trim(CoreText* t) {
    if (!t || t->len == 0) return core_rt_text_lit("", 0);
    int64_t start = 0;
    int64_t end = t->len;
    while (start < end && isspace((unsigned char)t->ptr[start])) start++;
    while (end > start && isspace((unsigned char)t->ptr[end - 1])) end--;
    int64_t n = end - start;
    char* buf = (char*)malloc((size_t)n + 1);
    if (!buf) core_rt_panic("out of memory");
    if (n > 0) memcpy(buf, t->ptr + start, (size_t)n);
    buf[n] = '\\0';
    return core_rt_text_alloc(buf, n);
}

CoreText* core_rt_text_upper(CoreText* t) {
    int64_t n = t ? t->len : 0;
    char* buf = (char*)malloc((size_t)n + 1);
    if (!buf) core_rt_panic("out of memory");
    for (int64_t i = 0; i < n; i++) buf[i] = (char)toupper((unsigned char)t->ptr[i]);
    buf[n] = '\\0';
    return core_rt_text_alloc(buf, n);
}

CoreText* core_rt_text_lower(CoreText* t) {
    int64_t n = t ? t->len : 0;
    char* buf = (char*)malloc((size_t)n + 1);
    if (!buf) core_rt_panic("out of memory");
    for (int64_t i = 0; i < n; i++) buf[i] = (char)tolower((unsigned char)t->ptr[i]);
    buf[n] = '\\0';
    return core_rt_text_alloc(buf, n);
}

CoreText* core_rt_text_replace(CoreText* s, CoreText* old_s, CoreText* new_s) {
    if (!s || !old_s || !new_s || old_s->len == 0) {
        if (s) { core_rt_retain(s); return s; }
        return core_rt_text_lit("", 0);
    }
    int64_t count = 0;
    const char* p = s->ptr;
    const char* end = s->ptr + s->len;
    while (p + old_s->len <= end) {
        if (memcmp(p, old_s->ptr, (size_t)old_s->len) == 0) {
            count++;
            p += old_s->len;
        } else {
            p++;
        }
    }
    int64_t out_len = s->len + count * (new_s->len - old_s->len);
    char* buf = (char*)malloc((size_t)out_len + 1);
    if (!buf) core_rt_panic("out of memory");
    char* dst = buf;
    p = s->ptr;
    while (p < end) {
        if (p + old_s->len <= end && memcmp(p, old_s->ptr, (size_t)old_s->len) == 0) {
            if (new_s->len > 0) memcpy(dst, new_s->ptr, (size_t)new_s->len);
            dst += new_s->len;
            p += old_s->len;
        } else {
            *dst++ = *p++;
        }
    }
    buf[out_len] = '\\0';
    return core_rt_text_alloc(buf, out_len);
}

int64_t core_rt_text_starts_with(CoreText* s, CoreText* p) {
    if (!s || !p || p->len > s->len) return 0;
    return memcmp(s->ptr, p->ptr, (size_t)p->len) == 0 ? 1 : 0;
}

int64_t core_rt_text_ends_with(CoreText* s, CoreText* suf) {
    if (!s || !suf || suf->len > s->len) return 0;
    return memcmp(s->ptr + (s->len - suf->len), suf->ptr, (size_t)suf->len) == 0 ? 1 : 0;
}

int64_t core_rt_text_find(CoreText* s, CoreText* sub) {
    if (!s || !sub) return -1;
    if (sub->len == 0) return 0;
    if (sub->len > s->len) return -1;
    for (int64_t i = 0; i <= s->len - sub->len; i++) {
        if (memcmp(s->ptr + i, sub->ptr, (size_t)sub->len) == 0) return i;
    }
    return -1;
}

CoreList* core_rt_text_split(CoreText* s, CoreText* sep) {
    CoreList* out = core_rt_list_new_arc(4, 1);
    if (!s) return out;
    if (!sep || sep->len == 0) {
        for (int64_t i = 0; i < s->len; i++) {
            core_list_push_owned(out, (int64_t)(uintptr_t)core_rt_text_index(s, i));
        }
        return out;
    }
    int64_t pos = 0;
    while (pos <= s->len) {
        int64_t found = -1;
        for (int64_t i = pos; i <= s->len - sep->len; i++) {
            if (memcmp(s->ptr + i, sep->ptr, (size_t)sep->len) == 0) {
                found = i;
                break;
            }
        }
        if (found < 0) {
            int64_t part_len = s->len - pos;
            char* buf = (char*)malloc((size_t)part_len + 1);
            if (!buf) core_rt_panic("out of memory");
            if (part_len > 0) memcpy(buf, s->ptr + pos, (size_t)part_len);
            buf[part_len] = '\\0';
            core_list_push_owned(out, (int64_t)(uintptr_t)core_rt_text_alloc(buf, part_len));
            break;
        }
        int64_t part_len = found - pos;
        char* buf = (char*)malloc((size_t)part_len + 1);
        if (!buf) core_rt_panic("out of memory");
        if (part_len > 0) memcpy(buf, s->ptr + pos, (size_t)part_len);
        buf[part_len] = '\\0';
        core_list_push_owned(out, (int64_t)(uintptr_t)core_rt_text_alloc(buf, part_len));
        pos = found + sep->len;
    }
    return out;
}

CoreText* core_rt_text_join(CoreList* items, CoreText* sep) {
    if (!items || items->len == 0) return core_rt_text_lit("", 0);
    int64_t sep_len = sep ? sep->len : 0;
    int64_t total = sep_len * (items->len - 1);
    for (int64_t i = 0; i < items->len; i++) {
        CoreText* el = (CoreText*)(uintptr_t)items->data[i];
        total += el ? el->len : 0;
    }
    char* buf = (char*)malloc((size_t)total + 1);
    if (!buf) core_rt_panic("out of memory");
    char* dst = buf;
    for (int64_t i = 0; i < items->len; i++) {
        if (i > 0 && sep_len > 0) {
            memcpy(dst, sep->ptr, (size_t)sep_len);
            dst += sep_len;
        }
        CoreText* el = (CoreText*)(uintptr_t)items->data[i];
        if (el && el->len > 0) {
            memcpy(dst, el->ptr, (size_t)el->len);
            dst += el->len;
        }
    }
    buf[total] = '\\0';
    return core_rt_text_alloc(buf, total);
}

/* --- Expanded List & Map Stdlib --- */

int64_t core_rt_list_contains(CoreList* lst, int64_t val, int64_t is_text) {
    if (!lst) return 0;
    for (int64_t i = 0; i < lst->len; i++) {
        if (is_text) {
            if (core_rt_text_eq((CoreText*)(uintptr_t)lst->data[i], (CoreText*)(uintptr_t)val)) return 1;
        } else {
            if (lst->data[i] == val) return 1;
        }
    }
    return 0;
}

void core_rt_list_reverse(CoreList* lst) {
    if (!lst || lst->len <= 1) return;
    for (int64_t i = 0, j = lst->len - 1; i < j; i++, j--) {
        int64_t tmp = lst->data[i];
        lst->data[i] = lst->data[j];
        lst->data[j] = tmp;
    }
}

static int core_rt_cmp_i64(const void* a, const void* b) {
    int64_t va = *(const int64_t*)a;
    int64_t vb = *(const int64_t*)b;
    return (va > vb) - (va < vb);
}

static int core_rt_cmp_f64(const void* a, const void* b) {
    double da = core_bits_to_f64(*(const int64_t*)a);
    double db = core_bits_to_f64(*(const int64_t*)b);
    return (da > db) - (da < db);
}

static int core_rt_cmp_text(const void* a, const void* b) {
    CoreText* ta = *(CoreText* const*)a;
    CoreText* tb = *(CoreText* const*)b;
    return strcmp(ta ? ta->ptr : "", tb ? tb->ptr : "");
}

void core_rt_list_sort(CoreList* lst, int64_t elem_kind) {
    if (!lst || lst->len <= 1) return;
    if (elem_kind == 1) qsort(lst->data, (size_t)lst->len, sizeof(int64_t), core_rt_cmp_f64);
    else if (elem_kind == 2) qsort(lst->data, (size_t)lst->len, sizeof(int64_t), core_rt_cmp_text);
    else qsort(lst->data, (size_t)lst->len, sizeof(int64_t), core_rt_cmp_i64);
}

int64_t core_rt_list_remove_at(CoreList* lst, int64_t idx, int64_t checked) {
    if (checked && (idx < 0 || idx >= lst->len)) {
        core_rt_panic("List.RemoveAt index out of bounds");
    }
    int64_t val = lst->data[idx];
    if (lst->elem_is_arc) core_rt_release((void*)(uintptr_t)val);
    for (int64_t i = idx; i < lst->len - 1; i++) {
        lst->data[i] = lst->data[i + 1];
    }
    lst->len--;
    return val;
}

void core_rt_list_clear(CoreList* lst) {
    if (!lst) return;
    if (lst->elem_is_arc) {
        for (int64_t i = 0; i < lst->len; i++) {
            core_rt_release((void*)(uintptr_t)lst->data[i]);
        }
    }
    lst->len = 0;
}

CoreList* core_rt_map_keys(CoreMap* m) {
    CoreList* out = core_rt_list_new_arc(m ? m->len : 0, m ? m->key_is_arc : 0);
    if (!m) return out;
    for (int64_t i = 0; i < m->cap; i++) {
        if (m->entries[i].used) {
            core_rt_list_push(out, m->entries[i].key);
        }
    }
    return out;
}

void core_rt_map_clear(CoreMap* m) {
    if (!m) return;
    for (int64_t i = 0; i < m->cap; i++) {
        if (m->entries[i].used) {
            if (m->key_is_arc) core_rt_release((void*)(uintptr_t)m->entries[i].key);
            if (m->val_is_arc) core_rt_release((void*)(uintptr_t)m->entries[i].val);
        }
    }
    memset(m->entries, 0, (size_t)m->cap * sizeof(CoreMapEntry));
    m->len = 0;
}

/* --- Json Stdlib --- */

static const char* core_json_skip_ws(const char* p) {
    while (*p && (*p == ' ' || *p == '\\t' || *p == '\\n' || *p == '\\r')) p++;
    return p;
}

static CoreText* core_json_read_string(const char** pp) {
    const char* p = *pp;
    if (*p != '"') return NULL;
    p++;
    size_t cap = 32;
    size_t len = 0;
    char* buf = (char*)malloc(cap);
    if (!buf) core_rt_panic("out of memory");
    while (*p && *p != '"') {
        char ch = *p++;
        if (ch == '\\\\') {
            if (!*p) { free(buf); return NULL; }
            char esc = *p++;
            if (esc == 'n') ch = '\\n';
            else if (esc == 't') ch = '\\t';
            else if (esc == 'r') ch = '\\r';
            else ch = esc;
        }
        if (len + 2 >= cap) {
            cap *= 2;
            char* nb = (char*)realloc(buf, cap);
            if (!nb) core_rt_panic("out of memory");
            buf = nb;
        }
        buf[len++] = ch;
    }
    if (*p != '"') { free(buf); return NULL; }
    p++;
    buf[len] = '\\0';
    *pp = p;
    return core_rt_text_alloc(buf, (int64_t)len);
}

static CoreText* core_json_read_primitive(const char** pp) {
    const char* p = *pp;
    const char* start = p;
    while (*p && *p != ',' && *p != '}' && *p != ']' && !isspace((unsigned char)*p)) p++;
    if (p == start) return NULL;
    int64_t len = (int64_t)(p - start);
    char* buf = (char*)malloc((size_t)len + 1);
    if (!buf) core_rt_panic("out of memory");
    memcpy(buf, start, (size_t)len);
    buf[len] = '\\0';
    *pp = p;
    return core_rt_text_alloc(buf, len);
}

static CoreEnum* core_json_err(const char* msg) {
    CoreText* t = core_rt_text_lit(msg, (int64_t)strlen(msg));
    CoreEnum* err = core_rt_enum_new_arc(1, 1, 1ULL);
    core_rt_enum_set(err, 0, (int64_t)(uintptr_t)t);
    core_rt_release(t);
    return err;
}

CoreEnum* core_rt_json_parse_object(CoreText* raw) {
    if (!raw || !raw->ptr) return core_json_err("empty JSON input");
    const char* p = core_json_skip_ws(raw->ptr);
    if (*p != '{') return core_json_err("expected '{' at start of JSON object");
    p = core_json_skip_ws(p + 1);
    CoreMap* m = core_rt_map_new_arc(1, 1, 1);
    if (*p == '}') {
        CoreEnum* ok = core_rt_enum_new_arc(0, 1, 1ULL);
        core_rt_enum_set(ok, 0, (int64_t)(uintptr_t)m);
        core_rt_release(m);
        return ok;
    }
    for (;;) {
        p = core_json_skip_ws(p);
        CoreText* k = core_json_read_string(&p);
        if (!k) { core_rt_release(m); return core_json_err("expected string key in JSON object"); }
        p = core_json_skip_ws(p);
        if (*p != ':') { core_rt_release(k); core_rt_release(m); return core_json_err("expected ':' after JSON key"); }
        p = core_json_skip_ws(p + 1);
        CoreText* v = (*p == '"') ? core_json_read_string(&p) : core_json_read_primitive(&p);
        if (!v) { core_rt_release(k); core_rt_release(m); return core_json_err("invalid value in JSON object"); }
        core_rt_map_set(m, (int64_t)(uintptr_t)k, (int64_t)(uintptr_t)v);
        core_rt_release(k);
        core_rt_release(v);
        p = core_json_skip_ws(p);
        if (*p == ',') { p++; continue; }
        if (*p == '}') {
            p = core_json_skip_ws(p + 1);
            if (*p != '\\0') { core_rt_release(m); return core_json_err("trailing characters after JSON object"); }
            CoreEnum* ok = core_rt_enum_new_arc(0, 1, 1ULL);
            core_rt_enum_set(ok, 0, (int64_t)(uintptr_t)m);
            core_rt_release(m);
            return ok;
        }
        core_rt_release(m);
        return core_json_err("expected ',' or '}' in JSON object");
    }
}

static void core_json_append_escaped(char** pbuf, size_t* plen, size_t* pcap, CoreText* t) {
    const char* s = (t && t->ptr) ? t->ptr : "";
    int64_t n = t ? t->len : 0;
    while (*plen + (size_t)n * 2 + 8 >= *pcap) {
        *pcap *= 2;
        char* nb = (char*)realloc(*pbuf, *pcap);
        if (!nb) core_rt_panic("out of memory");
        *pbuf = nb;
    }
    (*pbuf)[(*plen)++] = '"';
    for (int64_t i = 0; i < n; i++) {
        char c = s[i];
        if (c == '"' || c == '\\\\') { (*pbuf)[(*plen)++] = '\\\\'; (*pbuf)[(*plen)++] = c; }
        else if (c == '\\n') { (*pbuf)[(*plen)++] = '\\\\'; (*pbuf)[(*plen)++] = 'n'; }
        else if (c == '\\t') { (*pbuf)[(*plen)++] = '\\\\'; (*pbuf)[(*plen)++] = 't'; }
        else { (*pbuf)[(*plen)++] = c; }
    }
    (*pbuf)[(*plen)++] = '"';
}

CoreText* core_rt_json_stringify_map(CoreMap* m) {
    size_t cap = 64;
    size_t len = 0;
    char* buf = (char*)malloc(cap);
    if (!buf) core_rt_panic("out of memory");
    buf[len++] = '{';
    bool first = true;
    if (m) {
        for (int64_t i = 0; i < m->cap; i++) {
            if (!m->entries[i].used) continue;
            if (!first) {
                if (len + 4 >= cap) { cap *= 2; buf = (char*)realloc(buf, cap); }
                buf[len++] = ',';
            }
            first = false;
            core_json_append_escaped(&buf, &len, &cap, (CoreText*)(uintptr_t)m->entries[i].key);
            if (len + 4 >= cap) { cap *= 2; buf = (char*)realloc(buf, cap); }
            buf[len++] = ':';
            core_json_append_escaped(&buf, &len, &cap, (CoreText*)(uintptr_t)m->entries[i].val);
        }
    }
    if (len + 4 >= cap) { cap *= 2; buf = (char*)realloc(buf, cap); }
    buf[len++] = '}';
    buf[len] = '\\0';
    return core_rt_text_alloc(buf, (int64_t)len);
}

CoreEnum* core_rt_json_get(CoreText* raw, CoreText* key) {
    CoreEnum* parsed = core_rt_json_parse_object(raw);
    if (parsed->tag != 0) {
        core_rt_release(parsed);
        return core_rt_enum_new_arc(0, 0, 0); /* None */
    }
    CoreMap* m = (CoreMap*)(uintptr_t)parsed->fields[0];
    if (!core_rt_map_has(m, (int64_t)(uintptr_t)key)) {
        core_rt_release(parsed);
        return core_rt_enum_new_arc(0, 0, 0);
    }
    CoreEnum* some = core_rt_enum_new_arc(1, 1, 1ULL);
    core_rt_enum_set(some, 0, core_rt_map_get(m, (int64_t)(uintptr_t)key));
    core_rt_release(parsed);
    return some;
}

/* --- Time, Random, Sys & Dir Stdlib --- */

int64_t core_rt_time_now_ms(void) {
    struct timeval tv;
    gettimeofday(&tv, NULL);
    return (int64_t)tv.tv_sec * 1000LL + (int64_t)(tv.tv_usec / 1000LL);
}

void core_rt_time_sleep_ms(int64_t ms) {
    if (ms > 0) usleep((useconds_t)(ms * 1000));
}

static uint64_t core_rng_state = 0x9e3779b97f4a7c15ULL;

void core_rt_random_seed(int64_t seed) {
    core_rng_state = (uint64_t)seed;
    if (core_rng_state == 0) core_rng_state = 0x9e3779b97f4a7c15ULL;
}

static uint64_t core_rng_next(void) {
    uint64_t x = core_rng_state;
    x ^= x >> 12;
    x ^= x << 25;
    x ^= x >> 27;
    core_rng_state = x;
    return x * 0x2545F4914F6CDD1DULL;
}

int64_t core_rt_random_int(int64_t lo, int64_t hi) {
    if (hi < lo) core_rt_panic("Random.Int requires lo <= hi");
    uint64_t span = (uint64_t)(hi - lo) + 1ULL;
    return lo + (int64_t)(core_rng_next() % span);
}

double core_rt_random_float(void) {
    return (double)(core_rng_next() >> 11) * (1.0 / 9007199254740992.0);
}

static int core_saved_argc = 0;
static char** core_saved_argv = NULL;

void core_rt_set_args(int argc, char** argv) {
    core_saved_argc = argc;
    core_saved_argv = argv;
}

CoreList* core_rt_sys_args(void) {
    CoreList* lst = core_rt_list_new_arc(core_saved_argc > 0 ? core_saved_argc : 1, 1);
    for (int i = 0; i < core_saved_argc; i++) {
        const char* s = core_saved_argv[i] ? core_saved_argv[i] : "";
        core_list_push_owned(lst, (int64_t)(uintptr_t)core_rt_text_lit(s, (int64_t)strlen(s)));
    }
    return lst;
}

CoreEnum* core_rt_sys_env(CoreText* name) {
    const char* val = (name && name->ptr) ? getenv(name->ptr) : NULL;
    if (!val) return core_rt_enum_new_arc(0, 0, 0); /* None */
    CoreText* t = core_rt_text_lit(val, (int64_t)strlen(val));
    CoreEnum* some = core_rt_enum_new_arc(1, 1, 1ULL);
    core_rt_enum_set(some, 0, (int64_t)(uintptr_t)t);
    core_rt_release(t);
    return some;
}

void core_rt_sys_exit(int64_t code) {
    exit((int)code);
}

int64_t core_rt_sys_exec(CoreText* cmd) {
    if (!cmd || !cmd->ptr) return -1;
    return (int64_t)system(cmd->ptr);
}

int64_t core_rt_dir_exists(CoreText* path) {
    if (!path || !path->ptr) return 0;
    struct stat st;
    if (stat(path->ptr, &st) != 0) return 0;
    return S_ISDIR(st.st_mode) ? 1 : 0;
}

int64_t core_rt_dir_create(CoreText* path) {
    if (!path || !path->ptr) return 0;
    if (core_rt_dir_exists(path)) return 1;
    return mkdir(path->ptr, 0755) == 0 ? 1 : 0;
}

CoreList* core_rt_dir_list(CoreText* path) {
    CoreList* out = core_rt_list_new_arc(8, 1);
    if (!path || !path->ptr) return out;
    DIR* d = opendir(path->ptr);
    if (!d) return out;
    struct dirent* ent;
    while ((ent = readdir(d)) != NULL) {
        if (strcmp(ent->d_name, ".") == 0 || strcmp(ent->d_name, "..") == 0) continue;
        int64_t n = (int64_t)strlen(ent->d_name);
        char* copy = (char*)malloc((size_t)n + 1);
        if (!copy) core_rt_panic("out of memory");
        memcpy(copy, ent->d_name, (size_t)n + 1);
        core_list_push_owned(out, (int64_t)(uintptr_t)core_rt_text_alloc(copy, n));
    }
    closedir(d);
    core_rt_list_sort(out, 2);
    return out;
}

int64_t core_rt_dir_is_dir(CoreText* path) {
    return core_rt_dir_exists(path);
}

static void core_dir_walk_rec(const char* dir_path, CoreList* out) {
    DIR* d = opendir(dir_path);
    if (!d) return;
    struct dirent* ent;
    while ((ent = readdir(d)) != NULL) {
        if (strcmp(ent->d_name, ".") == 0 || strcmp(ent->d_name, "..") == 0) continue;
        size_t dlen = strlen(dir_path);
        size_t nlen = strlen(ent->d_name);
        int need_slash = (dlen > 0 && dir_path[dlen - 1] != '/') ? 1 : 0;
        size_t full_len = dlen + (size_t)need_slash + nlen;
        char* full = (char*)malloc(full_len + 1);
        if (!full) core_rt_panic("out of memory");
        memcpy(full, dir_path, dlen);
        if (need_slash) full[dlen] = '/';
        memcpy(full + dlen + need_slash, ent->d_name, nlen + 1);
        struct stat st;
        if (stat(full, &st) == 0 && S_ISDIR(st.st_mode)) {
            core_dir_walk_rec(full, out);
            free(full);
        } else {
            core_list_push_owned(out, (int64_t)(uintptr_t)core_rt_text_alloc(full, (int64_t)full_len));
        }
    }
    closedir(d);
}

CoreList* core_rt_dir_walk(CoreText* path) {
    CoreList* out = core_rt_list_new_arc(16, 1);
    if (!path || !path->ptr) return out;
    core_dir_walk_rec(path->ptr, out);
    core_rt_list_sort(out, 2);
    return out;
}

static CoreEnum* core_popen_read_result(const char* cmd) {
    FILE* fp = popen(cmd, "r");
    if (!fp) {
        CoreEnum* err = core_rt_enum_new_arc(1, 1, 1);
        core_rt_enum_set(err, 0, (int64_t)(uintptr_t)core_rt_text_lit("popen failed", 12));
        return err;
    }
    size_t cap = 4096;
    size_t len = 0;
    char* buf = (char*)malloc(cap);
    if (!buf) {
        pclose(fp);
        core_rt_panic("out of memory");
    }
    for (;;) {
        size_t n = fread(buf + len, 1, cap - len - 1, fp);
        len += n;
        if (n == 0) break;
        if (len + 1 >= cap) {
            cap *= 2;
            char* nb = (char*)realloc(buf, cap);
            if (!nb) {
                free(buf);
                pclose(fp);
                core_rt_panic("out of memory");
            }
            buf = nb;
        }
    }
    int status = pclose(fp);
    buf[len] = '\\0';
    if (status != 0) {
        free(buf);
        CoreEnum* err = core_rt_enum_new_arc(1, 1, 1);
        core_rt_enum_set(err, 0, (int64_t)(uintptr_t)core_rt_text_lit("command failed", 14));
        return err;
    }
    CoreText* txt = core_rt_text_alloc(buf, (int64_t)len);
    CoreEnum* ok = core_rt_enum_new_arc(0, 1, 1);
    core_rt_enum_set(ok, 0, (int64_t)(uintptr_t)txt);
    core_rt_release(txt);
    return ok;
}

CoreEnum* core_rt_sys_exec_output(CoreText* cmd) {
    if (!cmd || !cmd->ptr) {
        CoreEnum* err = core_rt_enum_new_arc(1, 1, 1);
        core_rt_enum_set(err, 0, (int64_t)(uintptr_t)core_rt_text_lit("empty command", 13));
        return err;
    }
    return core_popen_read_result(cmd->ptr);
}

int64_t core_rt_sys_exec_replace(CoreText* prog, CoreList* args) {
    if (!prog || !prog->ptr) return -1;
    int64_t argc_count = args ? args->len : 0;
    char** argv = (char**)calloc((size_t)(argc_count + 2), sizeof(char*));
    if (!argv) core_rt_panic("out of memory");
    argv[0] = (char*)prog->ptr;
    for (int64_t i = 0; i < argc_count; i++) {
        CoreText* a = (CoreText*)(uintptr_t)args->data[i];
        argv[i + 1] = (a && a->ptr) ? (char*)a->ptr : (char*)"";
    }
    argv[argc_count + 1] = NULL;
    int rc = execvp(prog->ptr, argv);
    free(argv);
    return (int64_t)rc;
}

CoreEnum* core_rt_net_https_get(CoreText* url) {
    if (!url || !url->ptr || url->len == 0) {
        CoreEnum* err = core_rt_enum_new_arc(1, 1, 1);
        core_rt_enum_set(err, 0, (int64_t)(uintptr_t)core_rt_text_lit("empty url", 9));
        return err;
    }
    size_t ulen = (size_t)url->len;
    size_t max_cmd = ulen * 4 + 32;
    char* cmd = (char*)malloc(max_cmd);
    if (!cmd) core_rt_panic("out of memory");
    size_t pos = 0;
    memcpy(cmd, "curl -fsSL '", 12);
    pos = 12;
    for (size_t i = 0; i < ulen; i++) {
        char c = url->ptr[i];
        if (c == '\\'') {
            memcpy(cmd + pos, "'\\\\''", 4);
            pos += 4;
        } else {
            cmd[pos++] = c;
        }
    }
    cmd[pos++] = '\\'';
    cmd[pos] = '\\0';
    CoreEnum* res = core_popen_read_result(cmd);
    free(cmd);
    return res;
}

void core_rt_assert(int64_t cond, CoreText* msg) {
    if (!cond) {
        core_rt_panic((msg && msg->ptr) ? msg->ptr : "assertion failed");
    }
}

int64_t core_rt_test_index(void) {
    if (core_saved_argc >= 2 && core_saved_argv[1]) {
        return (int64_t)strtoll(core_saved_argv[1], NULL, 10);
    }
    return -1;
}

/* --- Nested JsonValue --- */

static void core_json_drop(void* p) {
    CoreJson* j = (CoreJson*)p;
    if (j->str_val) core_rt_release(j->str_val);
    if (j->arr_val) core_rt_release(j->arr_val);
    if (j->obj_val) core_rt_release(j->obj_val);
}

CoreJson* core_rt_json_null(void) {
    CoreJson* j = (CoreJson*)core_arc_alloc(sizeof(CoreJson), 7, core_json_drop);
    j->kind = 0;
    return j;
}

CoreJson* core_rt_json_from_truth(int64_t b) {
    CoreJson* j = (CoreJson*)core_arc_alloc(sizeof(CoreJson), 7, core_json_drop);
    j->kind = 1;
    j->bool_val = b ? 1 : 0;
    return j;
}

CoreJson* core_rt_json_from_box(int64_t v) {
    CoreJson* j = (CoreJson*)core_arc_alloc(sizeof(CoreJson), 7, core_json_drop);
    j->kind = 2;
    j->num_val = (double)v;
    return j;
}

CoreJson* core_rt_json_from_f64(double v) {
    CoreJson* j = (CoreJson*)core_arc_alloc(sizeof(CoreJson), 7, core_json_drop);
    j->kind = 2;
    j->num_val = v;
    return j;
}

CoreJson* core_rt_json_from_text(CoreText* t) {
    CoreJson* j = (CoreJson*)core_arc_alloc(sizeof(CoreJson), 7, core_json_drop);
    j->kind = 3;
    if (t) { core_rt_retain(t); j->str_val = t; }
    else { j->str_val = core_rt_text_lit("", 0); }
    return j;
}

CoreJson* core_rt_json_empty_object(void) {
    CoreJson* j = (CoreJson*)core_arc_alloc(sizeof(CoreJson), 7, core_json_drop);
    j->kind = 5;
    j->obj_val = core_rt_map_new_arc(1, 1, 1);
    return j;
}

CoreJson* core_rt_json_empty_array(void) {
    CoreJson* j = (CoreJson*)core_arc_alloc(sizeof(CoreJson), 7, core_json_drop);
    j->kind = 4;
    j->arr_val = core_rt_list_new_arc(8, 1);
    return j;
}

static CoreJson* core_json_parse_value(const char** pp, const char** err_msg) {
    const char* p = core_json_skip_ws(*pp);
    if (!*p) { *err_msg = "unexpected end of JSON"; return NULL; }
    if (*p == 'n' && strncmp(p, "null", 4) == 0) { *pp = p + 4; return core_rt_json_null(); }
    if (*p == 't' && strncmp(p, "true", 4) == 0) { *pp = p + 4; return core_rt_json_from_truth(1); }
    if (*p == 'f' && strncmp(p, "false", 5) == 0) { *pp = p + 5; return core_rt_json_from_truth(0); }
    if (*p == '"') {
        CoreText* s = core_json_read_string(&p);
        if (!s) { *err_msg = "unterminated JSON string"; return NULL; }
        *pp = p;
        CoreJson* j = core_rt_json_from_text(s);
        core_rt_release(s);
        return j;
    }
    if (*p == '-' || isdigit((unsigned char)*p)) {
        char* endp = NULL;
        double num = strtod(p, &endp);
        if (endp == p) { *err_msg = "invalid JSON number"; return NULL; }
        *pp = endp;
        return core_rt_json_from_f64(num);
    }
    if (*p == '[') {
        p = core_json_skip_ws(p + 1);
        CoreJson* arr = core_rt_json_empty_array();
        if (*p == ']') { *pp = p + 1; return arr; }
        for (;;) {
            CoreJson* item = core_json_parse_value(&p, err_msg);
            if (!item) { core_rt_release(arr); return NULL; }
            core_rt_list_push(arr->arr_val, (int64_t)(uintptr_t)item);
            core_rt_release(item);
            p = core_json_skip_ws(p);
            if (*p == ',') { p++; continue; }
            if (*p == ']') { *pp = p + 1; return arr; }
            core_rt_release(arr);
            *err_msg = "expected ',' or ']' in JSON array";
            return NULL;
        }
    }
    if (*p == '{') {
        p = core_json_skip_ws(p + 1);
        CoreJson* obj = core_rt_json_empty_object();
        if (*p == '}') { *pp = p + 1; return obj; }
        for (;;) {
            p = core_json_skip_ws(p);
            CoreText* k = core_json_read_string(&p);
            if (!k) { core_rt_release(obj); *err_msg = "expected string key in JSON object"; return NULL; }
            p = core_json_skip_ws(p);
            if (*p != ':') { core_rt_release(k); core_rt_release(obj); *err_msg = "expected ':' after JSON key"; return NULL; }
            p++;
            CoreJson* val = core_json_parse_value(&p, err_msg);
            if (!val) { core_rt_release(k); core_rt_release(obj); return NULL; }
            core_rt_map_set(obj->obj_val, (int64_t)(uintptr_t)k, (int64_t)(uintptr_t)val);
            core_rt_release(k);
            core_rt_release(val);
            p = core_json_skip_ws(p);
            if (*p == ',') { p++; continue; }
            if (*p == '}') { *pp = p + 1; return obj; }
            core_rt_release(obj);
            *err_msg = "expected ',' or '}' in JSON object";
            return NULL;
        }
    }
    *err_msg = "unexpected character in JSON";
    return NULL;
}

CoreEnum* core_rt_json_parse(CoreText* raw) {
    if (!raw || !raw->ptr) return core_json_err("empty JSON input");
    const char* p = raw->ptr;
    const char* err_msg = "invalid JSON";
    CoreJson* root = core_json_parse_value(&p, &err_msg);
    if (!root) return core_json_err(err_msg);
    p = core_json_skip_ws(p);
    if (*p != '\\0') {
        core_rt_release(root);
        return core_json_err("trailing characters after JSON value");
    }
    CoreEnum* ok = core_rt_enum_new_arc(0, 1, 1ULL);
    core_rt_enum_set(ok, 0, (int64_t)(uintptr_t)root);
    core_rt_release(root);
    return ok;
}

int64_t core_rt_json_kind(CoreJson* j) { return j ? j->kind : 0; }
int64_t core_rt_json_as_truth(CoreJson* j) {
    if (!j || j->kind != 1) core_rt_panic("JsonValue is not Truth");
    return j->bool_val;
}
int64_t core_rt_json_as_box(CoreJson* j) {
    if (!j || j->kind != 2) core_rt_panic("JsonValue is not a number");
    return (int64_t)j->num_val;
}
double core_rt_json_as_f64(CoreJson* j) {
    if (!j || j->kind != 2) core_rt_panic("JsonValue is not a number");
    return j->num_val;
}
CoreText* core_rt_json_as_text(CoreJson* j) {
    if (!j || j->kind != 3) core_rt_panic("JsonValue is not Text");
    core_rt_retain(j->str_val);
    return j->str_val;
}
int64_t core_rt_json_len(CoreJson* j) {
    if (!j) return 0;
    if (j->kind == 4 && j->arr_val) return j->arr_val->len;
    if (j->kind == 5 && j->obj_val) return j->obj_val->len;
    return 0;
}
CoreEnum* core_rt_json_obj_get(CoreJson* j, CoreText* key) {
    if (!j || j->kind != 5 || !j->obj_val) return core_rt_enum_new_arc(0, 0, 0);
    if (!core_rt_map_has(j->obj_val, (int64_t)(uintptr_t)key)) return core_rt_enum_new_arc(0, 0, 0);
    CoreEnum* some = core_rt_enum_new_arc(1, 1, 1ULL);
    core_rt_enum_set(some, 0, core_rt_map_get(j->obj_val, (int64_t)(uintptr_t)key));
    return some;
}
CoreEnum* core_rt_json_arr_at(CoreJson* j, int64_t idx) {
    if (!j || j->kind != 4 || !j->arr_val || idx < 0 || idx >= j->arr_val->len) {
        return core_rt_enum_new_arc(0, 0, 0);
    }
    CoreEnum* some = core_rt_enum_new_arc(1, 1, 1ULL);
    core_rt_enum_set(some, 0, j->arr_val->data[idx]);
    return some;
}
CoreList* core_rt_json_keys(CoreJson* j) {
    if (!j || j->kind != 5 || !j->obj_val) return core_rt_list_new_arc(4, 1);
    return core_rt_map_keys(j->obj_val);
}
void core_rt_json_obj_set(CoreJson* j, CoreText* key, CoreJson* val) {
    if (!j || j->kind != 5 || !j->obj_val) core_rt_panic("JsonValue is not an object");
    core_rt_map_set(j->obj_val, (int64_t)(uintptr_t)key, (int64_t)(uintptr_t)val);
}
void core_rt_json_arr_push(CoreJson* j, CoreJson* val) {
    if (!j || j->kind != 4 || !j->arr_val) core_rt_panic("JsonValue is not an array");
    core_rt_list_push(j->arr_val, (int64_t)(uintptr_t)val);
}

static void core_json_sb_append(char** pbuf, size_t* plen, size_t* pcap, const char* s, size_t n) {
    while (*plen + n + 8 >= *pcap) {
        *pcap *= 2;
        char* nb = (char*)realloc(*pbuf, *pcap);
        if (!nb) core_rt_panic("out of memory");
        *pbuf = nb;
    }
    memcpy(*pbuf + *plen, s, n);
    *plen += n;
}

static void core_json_write_val(char** pbuf, size_t* plen, size_t* pcap, CoreJson* j) {
    if (!j || j->kind == 0) { core_json_sb_append(pbuf, plen, pcap, "null", 4); return; }
    if (j->kind == 1) {
        if (j->bool_val) core_json_sb_append(pbuf, plen, pcap, "true", 4);
        else core_json_sb_append(pbuf, plen, pcap, "false", 5);
        return;
    }
    if (j->kind == 2) {
        char numbuf[64];
        int n = snprintf(numbuf, sizeof(numbuf), "%.15g", j->num_val);
        if (n > 0) core_json_sb_append(pbuf, plen, pcap, numbuf, (size_t)n);
        return;
    }
    if (j->kind == 3) { core_json_append_escaped(pbuf, plen, pcap, j->str_val); return; }
    if (j->kind == 4) {
        core_json_sb_append(pbuf, plen, pcap, "[", 1);
        for (int64_t i = 0; i < j->arr_val->len; i++) {
            if (i > 0) core_json_sb_append(pbuf, plen, pcap, ",", 1);
            core_json_write_val(pbuf, plen, pcap, (CoreJson*)(uintptr_t)j->arr_val->data[i]);
        }
        core_json_sb_append(pbuf, plen, pcap, "]", 1);
        return;
    }
    if (j->kind == 5) {
        core_json_sb_append(pbuf, plen, pcap, "{", 1);
        bool first = true;
        for (int64_t i = 0; i < j->obj_val->cap; i++) {
            if (!j->obj_val->entries[i].used) continue;
            if (!first) core_json_sb_append(pbuf, plen, pcap, ",", 1);
            first = false;
            core_json_append_escaped(pbuf, plen, pcap, (CoreText*)(uintptr_t)j->obj_val->entries[i].key);
            core_json_sb_append(pbuf, plen, pcap, ":", 1);
            core_json_write_val(pbuf, plen, pcap, (CoreJson*)(uintptr_t)j->obj_val->entries[i].val);
        }
        core_json_sb_append(pbuf, plen, pcap, "}", 1);
    }
}

CoreText* core_rt_json_stringify(CoreJson* j) {
    size_t cap = 64;
    size_t len = 0;
    char* buf = (char*)malloc(cap);
    if (!buf) core_rt_panic("out of memory");
    core_json_write_val(&buf, &len, &cap, j);
    buf[len] = '\\0';
    return core_rt_text_alloc(buf, (int64_t)len);
}

/* --- POSIX Regex Stdlib --- */

static CoreEnum* core_regex_err(regex_t* re, int rc) {
    char msgbuf[256];
    regerror(rc, re, msgbuf, sizeof(msgbuf));
    CoreText* t = core_rt_text_lit(msgbuf, (int64_t)strlen(msgbuf));
    CoreEnum* err = core_rt_enum_new_arc(1, 1, 1ULL);
    core_rt_enum_set(err, 0, (int64_t)(uintptr_t)t);
    core_rt_release(t);
    return err;
}

CoreEnum* core_rt_regex_is_match(CoreText* pat, CoreText* text) {
    regex_t re;
    int rc = regcomp(&re, pat ? pat->ptr : "", REG_EXTENDED | REG_NOSUB);
    if (rc != 0) {
        CoreEnum* e = core_regex_err(&re, rc);
        regfree(&re);
        return e;
    }
    int matched = regexec(&re, text ? text->ptr : "", 0, NULL, 0) == 0 ? 1 : 0;
    regfree(&re);
    CoreEnum* ok = core_rt_enum_new_arc(0, 1, 0);
    core_rt_enum_set(ok, 0, matched);
    return ok;
}

CoreEnum* core_rt_regex_find(CoreText* pat, CoreText* text) {
    regex_t re;
    int rc = regcomp(&re, pat ? pat->ptr : "", REG_EXTENDED);
    if (rc != 0) {
        CoreEnum* e = core_regex_err(&re, rc);
        regfree(&re);
        return e;
    }
    const char* s = text ? text->ptr : "";
    regmatch_t m;
    CoreEnum* opt;
    if (regexec(&re, s, 1, &m, 0) == 0 && m.rm_so >= 0) {
        int64_t n = (int64_t)(m.rm_eo - m.rm_so);
        char* buf = (char*)malloc((size_t)n + 1);
        if (!buf) core_rt_panic("out of memory");
        if (n > 0) memcpy(buf, s + m.rm_so, (size_t)n);
        buf[n] = '\\0';
        CoreText* found = core_rt_text_alloc(buf, n);
        opt = core_rt_enum_new_arc(1, 1, 1ULL);
        core_rt_enum_set(opt, 0, (int64_t)(uintptr_t)found);
        core_rt_release(found);
    } else {
        opt = core_rt_enum_new_arc(0, 0, 0);
    }
    regfree(&re);
    CoreEnum* ok = core_rt_enum_new_arc(0, 1, 1ULL);
    core_rt_enum_set(ok, 0, (int64_t)(uintptr_t)opt);
    core_rt_release(opt);
    return ok;
}

CoreEnum* core_rt_regex_find_all(CoreText* pat, CoreText* text) {
    regex_t re;
    int rc = regcomp(&re, pat ? pat->ptr : "", REG_EXTENDED);
    if (rc != 0) {
        CoreEnum* e = core_regex_err(&re, rc);
        regfree(&re);
        return e;
    }
    CoreList* out = core_rt_list_new_arc(8, 1);
    const char* s = text ? text->ptr : "";
    int64_t pos = 0;
    int64_t slen = text ? text->len : 0;
    regmatch_t m;
    while (pos <= slen && regexec(&re, s + pos, 1, &m, pos > 0 ? REG_NOTBOL : 0) == 0 && m.rm_so >= 0) {
        int64_t n = (int64_t)(m.rm_eo - m.rm_so);
        char* buf = (char*)malloc((size_t)n + 1);
        if (!buf) core_rt_panic("out of memory");
        if (n > 0) memcpy(buf, s + pos + m.rm_so, (size_t)n);
        buf[n] = '\\0';
        core_list_push_owned(out, (int64_t)(uintptr_t)core_rt_text_alloc(buf, n));
        pos += (m.rm_eo > 0) ? m.rm_eo : 1;
    }
    regfree(&re);
    CoreEnum* ok = core_rt_enum_new_arc(0, 1, 1ULL);
    core_rt_enum_set(ok, 0, (int64_t)(uintptr_t)out);
    core_rt_release(out);
    return ok;
}

CoreEnum* core_rt_regex_replace(CoreText* pat, CoreText* text, CoreText* repl) {
    regex_t re;
    int rc = regcomp(&re, pat ? pat->ptr : "", REG_EXTENDED);
    if (rc != 0) {
        CoreEnum* e = core_regex_err(&re, rc);
        regfree(&re);
        return e;
    }
    const char* s = text ? text->ptr : "";
    int64_t slen = text ? text->len : 0;
    const char* r = repl ? repl->ptr : "";
    size_t rlen = repl ? (size_t)repl->len : 0;
    size_t cap = 64;
    size_t len = 0;
    char* buf = (char*)malloc(cap);
    if (!buf) core_rt_panic("out of memory");
    int64_t pos = 0;
    regmatch_t m;
    while (pos <= slen && regexec(&re, s + pos, 1, &m, pos > 0 ? REG_NOTBOL : 0) == 0 && m.rm_so >= 0) {
        if (m.rm_so > 0) core_json_sb_append(&buf, &len, &cap, s + pos, (size_t)m.rm_so);
        if (rlen > 0) core_json_sb_append(&buf, &len, &cap, r, rlen);
        if (m.rm_eo == 0) {
            if (pos < slen) core_json_sb_append(&buf, &len, &cap, s + pos, 1);
            pos++;
        } else {
            pos += m.rm_eo;
        }
    }
    if (pos < slen) core_json_sb_append(&buf, &len, &cap, s + pos, (size_t)(slen - pos));
    buf[len] = '\\0';
    regfree(&re);
    CoreText* res_t = core_rt_text_alloc(buf, (int64_t)len);
    CoreEnum* ok = core_rt_enum_new_arc(0, 1, 1ULL);
    core_rt_enum_set(ok, 0, (int64_t)(uintptr_t)res_t);
    core_rt_release(res_t);
    return ok;
}

/* --- Thread-Safe Mutex<T> & Channel<T> --- */

static void core_mutex_drop(void* p) {
    CoreMutex* m = (CoreMutex*)p;
    if (m->val_is_arc) core_rt_release((void*)(uintptr_t)m->val);
    pthread_mutex_destroy(&m->mu);
}

CoreMutex* core_rt_mutex_new(int64_t init_val, int64_t val_is_arc) {
    CoreMutex* m = (CoreMutex*)core_arc_alloc(sizeof(CoreMutex), 8, core_mutex_drop);
    pthread_mutex_init(&m->mu, NULL);
    m->val_is_arc = val_is_arc;
    if (val_is_arc) core_rt_retain((void*)(uintptr_t)init_val);
    m->val = init_val;
    return m;
}

int64_t core_rt_mutex_get(CoreMutex* m) {
    pthread_mutex_lock(&m->mu);
    int64_t v = m->val;
    if (m->val_is_arc) core_rt_retain((void*)(uintptr_t)v);
    pthread_mutex_unlock(&m->mu);
    return v;
}

void core_rt_mutex_set(CoreMutex* m, int64_t val) {
    pthread_mutex_lock(&m->mu);
    if (m->val_is_arc) {
        core_rt_retain((void*)(uintptr_t)val);
        core_rt_release((void*)(uintptr_t)m->val);
    }
    m->val = val;
    pthread_mutex_unlock(&m->mu);
}

void core_rt_mutex_lock(CoreMutex* m) { pthread_mutex_lock(&m->mu); }
void core_rt_mutex_unlock(CoreMutex* m) { pthread_mutex_unlock(&m->mu); }
int64_t core_rt_mutex_get_unlocked(CoreMutex* m) { return m->val; }
void core_rt_mutex_set_unlocked(CoreMutex* m, int64_t val) {
    if (m->val_is_arc) {
        core_rt_retain((void*)(uintptr_t)val);
        core_rt_release((void*)(uintptr_t)m->val);
    }
    m->val = val;
}

static void core_chan_drop(void* p) {
    CoreChannel* ch = (CoreChannel*)p;
    if (ch->buf) {
        if (ch->elem_is_arc) {
            for (int64_t i = 0; i < ch->len; i++) {
                int64_t idx = (ch->head + i) % ch->cap;
                core_rt_release((void*)(uintptr_t)ch->buf[idx]);
            }
        }
        free(ch->buf);
    }
    pthread_cond_destroy(&ch->cv);
    pthread_mutex_destroy(&ch->mu);
}

CoreChannel* core_rt_chan_new(int64_t elem_is_arc) {
    CoreChannel* ch = (CoreChannel*)core_arc_alloc(sizeof(CoreChannel), 9, core_chan_drop);
    pthread_mutex_init(&ch->mu, NULL);
    pthread_cond_init(&ch->cv, NULL);
    ch->cap = 16;
    ch->buf = (int64_t*)calloc((size_t)ch->cap, sizeof(int64_t));
    if (!ch->buf) core_rt_panic("out of memory");
    ch->head = 0;
    ch->tail = 0;
    ch->len = 0;
    ch->closed = 0;
    ch->elem_is_arc = elem_is_arc;
    return ch;
}

void core_rt_chan_send(CoreChannel* ch, int64_t val) {
    pthread_mutex_lock(&ch->mu);
    if (ch->closed) {
        pthread_mutex_unlock(&ch->mu);
        core_rt_panic("Channel.Send called on closed Channel");
    }
    if (ch->len >= ch->cap) {
        int64_t new_cap = ch->cap * 2;
        int64_t* nb = (int64_t*)calloc((size_t)new_cap, sizeof(int64_t));
        if (!nb) core_rt_panic("out of memory");
        for (int64_t i = 0; i < ch->len; i++) {
            nb[i] = ch->buf[(ch->head + i) % ch->cap];
        }
        free(ch->buf);
        ch->buf = nb;
        ch->head = 0;
        ch->tail = ch->len;
        ch->cap = new_cap;
    }
    if (ch->elem_is_arc) core_rt_retain((void*)(uintptr_t)val);
    ch->buf[ch->tail] = val;
    ch->tail = (ch->tail + 1) % ch->cap;
    ch->len++;
    pthread_cond_signal(&ch->cv);
    pthread_mutex_unlock(&ch->mu);
}

CoreEnum* core_rt_chan_recv(CoreChannel* ch) {
    pthread_mutex_lock(&ch->mu);
    while (ch->len == 0 && !ch->closed) {
        pthread_cond_wait(&ch->cv, &ch->mu);
    }
    if (ch->len == 0 && ch->closed) {
        pthread_mutex_unlock(&ch->mu);
        return core_rt_enum_new_arc(0, 0, 0);
    }
    int64_t v = ch->buf[ch->head];
    ch->head = (ch->head + 1) % ch->cap;
    ch->len--;
    pthread_mutex_unlock(&ch->mu);
    CoreEnum* some = core_rt_enum_new_arc(1, 1, ch->elem_is_arc ? 1ULL : 0ULL);
    some->fields[0] = v; /* transfer +1 ownership from channel */
    return some;
}

CoreEnum* core_rt_chan_try_recv(CoreChannel* ch) {
    pthread_mutex_lock(&ch->mu);
    if (ch->len == 0) {
        pthread_mutex_unlock(&ch->mu);
        return core_rt_enum_new_arc(0, 0, 0);
    }
    int64_t v = ch->buf[ch->head];
    ch->head = (ch->head + 1) % ch->cap;
    ch->len--;
    pthread_mutex_unlock(&ch->mu);
    CoreEnum* some = core_rt_enum_new_arc(1, 1, ch->elem_is_arc ? 1ULL : 0ULL);
    some->fields[0] = v;
    return some;
}

void core_rt_chan_close(CoreChannel* ch) {
    pthread_mutex_lock(&ch->mu);
    ch->closed = 1;
    pthread_cond_broadcast(&ch->cv);
    pthread_mutex_unlock(&ch->mu);
}

int64_t core_rt_chan_len(CoreChannel* ch) {
    pthread_mutex_lock(&ch->mu);
    int64_t n = ch->len;
    pthread_mutex_unlock(&ch->mu);
    return n;
}

/* --- First-Class Closures --- */

static void core_closure_drop(void* p) {
    CoreClosure* c = (CoreClosure*)p;
    if (c->env) {
        for (int64_t i = 0; i < c->env_count && i < 64; i++) {
            if ((c->env_arc_mask >> i) & 1ULL) {
                core_rt_release((void*)(uintptr_t)c->env[i]);
            }
        }
        free(c->env);
    }
}

CoreClosure* core_rt_closure_new(CoreClosureFn fn_ptr, int64_t env_count, uint64_t env_arc_mask) {
    CoreClosure* c = (CoreClosure*)core_arc_alloc(sizeof(CoreClosure), 10, core_closure_drop);
    c->fn_ptr = fn_ptr;
    c->env_count = env_count;
    c->env_arc_mask = env_arc_mask;
    c->env = env_count > 0 ? (int64_t*)calloc((size_t)env_count, sizeof(int64_t)) : NULL;
    if (env_count > 0 && !c->env) core_rt_panic("out of memory");
    return c;
}

void core_rt_closure_set_env(CoreClosure* c, int64_t idx, int64_t val) {
    if (!c || idx < 0 || idx >= c->env_count) core_rt_panic("closure env index out of bounds");
    if (idx < 64 && ((c->env_arc_mask >> idx) & 1ULL)) {
        core_rt_retain((void*)(uintptr_t)val);
        core_rt_release((void*)(uintptr_t)c->env[idx]);
    }
    c->env[idx] = val;
}

int64_t core_rt_closure_call0(CoreClosure* c) {
    if (!c || !c->fn_ptr) core_rt_panic("null closure");
    return c->fn_ptr(c->env, NULL);
}
int64_t core_rt_closure_call1(CoreClosure* c, int64_t a0) {
    if (!c || !c->fn_ptr) core_rt_panic("null closure");
    int64_t args[1] = {a0};
    return c->fn_ptr(c->env, args);
}
int64_t core_rt_closure_call2(CoreClosure* c, int64_t a0, int64_t a1) {
    if (!c || !c->fn_ptr) core_rt_panic("null closure");
    int64_t args[2] = {a0, a1};
    return c->fn_ptr(c->env, args);
}
int64_t core_rt_closure_call3(CoreClosure* c, int64_t a0, int64_t a1, int64_t a2) {
    if (!c || !c->fn_ptr) core_rt_panic("null closure");
    int64_t args[3] = {a0, a1, a2};
    return c->fn_ptr(c->env, args);
}
int64_t core_rt_closure_call4(CoreClosure* c, int64_t a0, int64_t a1, int64_t a2, int64_t a3) {
    if (!c || !c->fn_ptr) core_rt_panic("null closure");
    int64_t args[4] = {a0, a1, a2, a3};
    return c->fn_ptr(c->env, args);
}
int64_t core_rt_closure_call5(CoreClosure* c, int64_t a0, int64_t a1, int64_t a2, int64_t a3, int64_t a4) {
    if (!c || !c->fn_ptr) core_rt_panic("null closure");
    int64_t args[5] = {a0, a1, a2, a3, a4};
    return c->fn_ptr(c->env, args);
}

/* --- Dynamic Dispatch (Dyn <Contract>) --- */

static void core_dyn_drop(void* ptr) {
    CoreDyn* d = (CoreDyn*)ptr;
    if (d->data_is_arc && d->data) {
        core_rt_release(d->data);
    }
}

CoreDyn* core_rt_dyn_new(void* data, const void** vtable, int64_t data_is_arc) {
    CoreDyn* d = (CoreDyn*)core_arc_alloc(sizeof(CoreDyn), 11, core_dyn_drop);
    d->data = data;
    d->vtable = vtable;
    d->data_is_arc = data_is_arc;
    if (data_is_arc && data) {
        core_rt_retain(data);
    }
    return d;
}

void* core_rt_dyn_data(CoreDyn* d) {
    if (!d) core_rt_panic("null Dyn object");
    return d->data;
}

const void** core_rt_dyn_vtable(CoreDyn* d) {
    if (!d) core_rt_panic("null Dyn object");
    return d->vtable;
}

/* --- Async / Await Tasks (Task<T>) --- */

static void* core_task_tramp(void* raw) {
    CoreTask* t = (CoreTask*)raw;
    int64_t res = (int64_t)(uintptr_t)t->runner(t->arg);
    pthread_mutex_lock(&t->mu);
    t->result = res;
    pthread_mutex_unlock(&t->mu);
    return NULL;
}

static void core_task_drop(void* ptr) {
    CoreTask* t = (CoreTask*)ptr;
    if (!t->joined) {
        pthread_join(t->thread, NULL);
        t->joined = 1;
    }
    if (t->res_is_arc && t->result) {
        core_rt_release((void*)(uintptr_t)t->result);
    }
    pthread_mutex_destroy(&t->mu);
}

CoreTask* core_rt_task_spawn(void* (*runner)(void*), void* arg, int64_t res_is_arc) {
    CoreTask* t = (CoreTask*)core_arc_alloc(sizeof(CoreTask), 12, core_task_drop);
    pthread_mutex_init(&t->mu, NULL);
    t->runner = runner;
    t->arg = arg;
    t->result = 0;
    t->res_is_arc = res_is_arc;
    t->joined = 0;
    if (pthread_create(&t->thread, NULL, core_task_tramp, t) != 0) {
        pthread_mutex_destroy(&t->mu);
        core_rt_panic("pthread_create failed for Async Task");
    }
    return t;
}

int64_t core_rt_task_await(CoreTask* t) {
    if (!t) core_rt_panic("null Task");
    if (!t->joined) {
        pthread_join(t->thread, NULL);
        t->joined = 1;
    }
    int64_t r = t->result;
    if (t->res_is_arc && r) {
        core_rt_retain((void*)(uintptr_t)r);
    }
    return r;
}
"""

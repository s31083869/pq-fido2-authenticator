/*
 * 量測用 WASM 橋接程式（Day 14 平台 ②）。
 *
 * 為什麼另外寫一份：Extension 的 pq_bridge.wasm 只有 5 個簽章演算法、只匯出產生金鑰與簽章，
 * 量不到驗章與 ML-KEM（day-14.md 架構背景 2、決策 Q12）。這份只給 benchmark/ 使用，不進 Extension。
 *
 * 設計：JavaScript 先用 bench_sig_new／bench_kem_new 依 liboqs 名稱建立一個演算法物件（handle），
 * 之後每次計時只呼叫單純的 keypair／sign／verify 或 keypair／encaps／decaps，
 * 讓計時不包含 OQS_SIG_new 的記憶體配置，與 Python（liboqs-python 物件）和原生 C（speed_sig）的做法一致。
 * 所有函式回傳 0 表示成功；負值表示錯誤（-1 參數錯誤、-3 liboqs 回報失敗）。
 */
#include <stddef.h>
#include <stdint.h>

#include <oqs/oqs.h>

#ifndef EMSCRIPTEN_KEEPALIVE
#define EMSCRIPTEN_KEEPALIVE __attribute__((used))
#endif

/*
 * 建立簽章演算法物件。輸入：liboqs 名稱（以 0 結尾的字串，例如 "Falcon-512"）。
 * 輸出：OQS_SIG 指標；這份 WASM 沒有編進該演算法時回傳 0（NULL）。
 */
EMSCRIPTEN_KEEPALIVE OQS_SIG *bench_sig_new(const char *name) { return OQS_SIG_new(name); }

/* 查詢簽章演算法的大小（bytes）。which：0 公鑰、1 私鑰、2 簽章（上限）。 */
EMSCRIPTEN_KEEPALIVE int32_t bench_sig_size(const OQS_SIG *sig, int32_t which) {
    switch (which) {
        case 0:
            return (int32_t)sig->length_public_key;
        case 1:
            return (int32_t)sig->length_secret_key;
        case 2:
            return (int32_t)sig->length_signature;
        default:
            return -1;
    }
}

/* KeyGen：產生一組金鑰，寫入 pk、sk（呼叫端依 bench_sig_size 配置好空間）。 */
EMSCRIPTEN_KEEPALIVE int32_t bench_sig_keypair(const OQS_SIG *sig, uint8_t *pk, uint8_t *sk) {
    return OQS_SIG_keypair(sig, pk, sk) == OQS_SUCCESS ? 0 : -3;
}

/*
 * Sign：用 sk 簽 msg，簽章寫入 sig_out，實際長度寫入 *sig_len_out。
 * Falcon 不補滿格式的長度每次不同，所以長度要另外傳回（Falcon 規格 v1.2 第 3.11.6 節）。
 */
EMSCRIPTEN_KEEPALIVE int32_t bench_sig_sign(const OQS_SIG *sig, uint8_t *sig_out, uint32_t *sig_len_out,
                                            const uint8_t *msg, uint32_t msg_len, const uint8_t *sk) {
    size_t len = 0;
    if (OQS_SIG_sign(sig, sig_out, &len, msg, (size_t)msg_len, sk) != OQS_SUCCESS) {
        return -3;
    }
    *sig_len_out = (uint32_t)len;
    return 0;
}

/* Verify：用 pk 驗 msg 的簽章。回傳 0 表示驗章成功，-3 表示簽章無效。 */
EMSCRIPTEN_KEEPALIVE int32_t bench_sig_verify(const OQS_SIG *sig, const uint8_t *msg, uint32_t msg_len,
                                              const uint8_t *signature, uint32_t sig_len, const uint8_t *pk) {
    return OQS_SIG_verify(sig, msg, (size_t)msg_len, signature, (size_t)sig_len, pk) == OQS_SUCCESS ? 0 : -3;
}

/* 釋放 bench_sig_new 建立的物件。 */
EMSCRIPTEN_KEEPALIVE void bench_sig_free(OQS_SIG *sig) { OQS_SIG_free(sig); }

/* 建立 KEM 演算法物件。輸入：liboqs 名稱（例如 "ML-KEM-768"）。輸出：OQS_KEM 指標，沒有編進時回傳 0。 */
EMSCRIPTEN_KEEPALIVE OQS_KEM *bench_kem_new(const char *name) { return OQS_KEM_new(name); }

/* 查詢 KEM 的大小（bytes）。which：0 封裝金鑰 ek、1 解封裝金鑰 dk、2 密文、3 共享秘密。 */
EMSCRIPTEN_KEEPALIVE int32_t bench_kem_size(const OQS_KEM *kem, int32_t which) {
    switch (which) {
        case 0:
            return (int32_t)kem->length_public_key;
        case 1:
            return (int32_t)kem->length_secret_key;
        case 2:
            return (int32_t)kem->length_ciphertext;
        case 3:
            return (int32_t)kem->length_shared_secret;
        default:
            return -1;
    }
}

/* KeyGen：產生 ek（寫入 pk）與 dk（寫入 sk）。 */
EMSCRIPTEN_KEEPALIVE int32_t bench_kem_keypair(const OQS_KEM *kem, uint8_t *pk, uint8_t *sk) {
    return OQS_KEM_keypair(kem, pk, sk) == OQS_SUCCESS ? 0 : -3;
}

/* Encaps：用接收方的 ek 產生密文 ct 與共享秘密 ss（FIPS 203 ML-KEM.Encaps）。 */
EMSCRIPTEN_KEEPALIVE int32_t bench_kem_encaps(const OQS_KEM *kem, uint8_t *ct, uint8_t *ss, const uint8_t *pk) {
    return OQS_KEM_encaps(kem, ct, ss, pk) == OQS_SUCCESS ? 0 : -3;
}

/* Decaps：用 dk 從密文 ct 取回共享秘密 ss（FIPS 203 ML-KEM.Decaps）。 */
EMSCRIPTEN_KEEPALIVE int32_t bench_kem_decaps(const OQS_KEM *kem, uint8_t *ss, const uint8_t *ct, const uint8_t *sk) {
    return OQS_KEM_decaps(kem, ss, ct, sk) == OQS_SUCCESS ? 0 : -3;
}

/* 釋放 bench_kem_new 建立的物件。 */
EMSCRIPTEN_KEEPALIVE void bench_kem_free(OQS_KEM *kem) { OQS_KEM_free(kem); }

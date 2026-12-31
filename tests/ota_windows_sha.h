/* Host tests only: Windows CNG supplies real SHA256 behind the mbedTLS-shaped API. */
#pragma once
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <bcrypt.h>
typedef struct {BCRYPT_ALG_HANDLE algorithm;BCRYPT_HASH_HANDLE hash;} mbedtls_sha256_context;
static void mbedtls_sha256_init(mbedtls_sha256_context *c){memset(c,0,sizeof(*c));}
static int mbedtls_sha256_starts(mbedtls_sha256_context *c,int is224){
 if(is224)return -1;
 if(BCryptOpenAlgorithmProvider(&c->algorithm,BCRYPT_SHA256_ALGORITHM,NULL,0)!=0)return -1;
 return BCryptCreateHash(c->algorithm,&c->hash,NULL,0,NULL,0,0)==0?0:-1;
}
static int mbedtls_sha256_update(mbedtls_sha256_context *c,const unsigned char *p,size_t n){return BCryptHashData(c->hash,(PUCHAR)p,(ULONG)n,0)==0?0:-1;}
static int mbedtls_sha256_finish(mbedtls_sha256_context *c,unsigned char *out){return BCryptFinishHash(c->hash,out,32,0)==0?0:-1;}
static void mbedtls_sha256_free(mbedtls_sha256_context *c){if(c->hash)BCryptDestroyHash(c->hash);if(c->algorithm)BCryptCloseAlgorithmProvider(c->algorithm,0);}

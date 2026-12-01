package com.jura.jura_backend.security;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.jura.jura_backend.client.PythonRagClient;
import com.jura.jura_backend.config.StartupSecretValidator;
import com.jura.jura_backend.controller.HealthController;
import io.jsonwebtoken.JwtException;
import org.junit.jupiter.api.Test;
import org.springframework.mock.env.MockEnvironment;
import org.springframework.mock.web.MockFilterChain;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.security.core.userdetails.User;
import org.springframework.security.core.userdetails.UserDetails;
import org.springframework.test.util.ReflectionTestUtils;

import javax.sql.DataSource;
import java.sql.Connection;
import java.util.ArrayList;
import java.util.Base64;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.atomic.AtomicLong;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class SecurityHardeningTest {

    private static final String TEST_B64_SECRET =
            "404E635266556A586E3272357538782F413F4428472B4B6250645367566B5970";

    private StartupSecretValidator prodValidator() {
        MockEnvironment prodEnv = new MockEnvironment();
        prodEnv.setActiveProfiles("prod");
        StartupSecretValidator v = new StartupSecretValidator(prodEnv);
        String valid32ByteSecret = Base64.getEncoder().encodeToString(new byte[32]);
        ReflectionTestUtils.setField(v, "jwtSecret", valid32ByteSecret);
        ReflectionTestUtils.setField(v, "jwtIssuer", "jura-backend");
        ReflectionTestUtils.setField(v, "jwtAudience", "jura-frontend");
        ReflectionTestUtils.setField(v, "corsAllowedOrigins", List.of("https://jura.example.com"));
        ReflectionTestUtils.setField(v, "internalApiToken", "real-token");
        ReflectionTestUtils.setField(v, "dbPassword", "strong-db-pass");
        return v;
    }

    @Test
    void startupSecretValidatorValidatesJwtSecretLengthFormatAndCorsHttpsInProd() {
        // Dev/test compatibility with fallback secrets and localhost CORS
        MockEnvironment devEnv = new MockEnvironment();
        devEnv.setActiveProfiles("dev");
        StartupSecretValidator devValidator = new StartupSecretValidator(devEnv);
        ReflectionTestUtils.setField(devValidator, "jwtSecret", TEST_B64_SECRET);
        ReflectionTestUtils.setField(devValidator, "jwtIssuer", "");
        ReflectionTestUtils.setField(devValidator, "jwtAudience", "");
        ReflectionTestUtils.setField(devValidator, "corsAllowedOrigins", List.of("http://localhost:5173"));
        ReflectionTestUtils.setField(devValidator, "internalApiToken", "");
        ReflectionTestUtils.setField(devValidator, "dbPassword", "postgres");
        assertDoesNotThrow(devValidator::validate);

        // Valid 32-byte and 48-byte secrets in prod
        StartupSecretValidator v32 = prodValidator();
        assertDoesNotThrow(v32::validate);
        ReflectionTestUtils.setField(v32, "jwtSecret", Base64.getEncoder().encodeToString(new byte[48]));
        assertDoesNotThrow(v32::validate);

        // Shorter than 32 decoded bytes
        StartupSecretValidator vShort = prodValidator();
        ReflectionTestUtils.setField(vShort, "jwtSecret", Base64.getEncoder().encodeToString(new byte[16]));
        assertThrows(IllegalStateException.class, vShort::validate);

        // Malformed Base64
        StartupSecretValidator vMalformed = prodValidator();
        ReflectionTestUtils.setField(vMalformed, "jwtSecret", "not-valid-base64!!!");
        assertThrows(IllegalStateException.class, vMalformed::validate);

        // Missing / blank secret
        StartupSecretValidator vBlank = prodValidator();
        ReflectionTestUtils.setField(vBlank, "jwtSecret", "   ");
        assertThrows(IllegalStateException.class, vBlank::validate);

        // Default dev secret
        StartupSecretValidator vDefault = prodValidator();
        ReflectionTestUtils.setField(vDefault, "jwtSecret", TEST_B64_SECRET);
        assertThrows(IllegalStateException.class, vDefault::validate);

        // Missing issuer / audience
        StartupSecretValidator vNoIssuer = prodValidator();
        ReflectionTestUtils.setField(vNoIssuer, "jwtIssuer", "");
        assertThrows(IllegalStateException.class, vNoIssuer::validate);

        StartupSecretValidator vNoAudience = prodValidator();
        ReflectionTestUtils.setField(vNoAudience, "jwtAudience", "");
        assertThrows(IllegalStateException.class, vNoAudience::validate);

        // CORS: empty, wildcard, http://, localhost, loopback
        for (List<String> badOrigins : List.of(
                List.<String>of(),
                List.of("*"),
                List.of("http://jura.example.com"),
                List.of("https://localhost:5173"),
                List.of("https://127.0.0.1:5173")
        )) {
            StartupSecretValidator vCors = prodValidator();
            ReflectionTestUtils.setField(vCors, "corsAllowedOrigins", badOrigins);
            assertThrows(IllegalStateException.class, vCors::validate, "Expected failure for " + badOrigins);
        }
    }

    @Test
    void jwtServiceValidatesConfiguredIssuerAndAudience() {
        JwtService issuerSvc = new JwtService();
        ReflectionTestUtils.setField(issuerSvc, "secretKey", TEST_B64_SECRET);
        ReflectionTestUtils.setField(issuerSvc, "jwtExpirationMs", 60_000L);
        ReflectionTestUtils.setField(issuerSvc, "issuer", "jura-backend");
        ReflectionTestUtils.setField(issuerSvc, "audience", "jura-frontend");

        UserDetails user = new User("alice@example.com", "hash", Collections.emptyList());
        String token = issuerSvc.generateToken(user);
        assertTrue(issuerSvc.isTokenValid(token, user));

        JwtService wrongAudienceSvc = new JwtService();
        ReflectionTestUtils.setField(wrongAudienceSvc, "secretKey", TEST_B64_SECRET);
        ReflectionTestUtils.setField(wrongAudienceSvc, "jwtExpirationMs", 60_000L);
        ReflectionTestUtils.setField(wrongAudienceSvc, "issuer", "jura-backend");
        ReflectionTestUtils.setField(wrongAudienceSvc, "audience", "other-audience");

        assertThrows(JwtException.class, () -> wrongAudienceSvc.isTokenValid(token, user));
    }

    @Test
    void rateLimitFilterBlocksExcessAuthRequestsWith429() throws Exception {
        RateLimitFilter filter = new RateLimitFilter(new ObjectMapper().findAndRegisterModules());
        ReflectionTestUtils.setField(filter, "enabled", true);
        ReflectionTestUtils.setField(filter, "authRequestsPerMinute", 2);
        ReflectionTestUtils.setField(filter, "queryRequestsPerMinute", 30);

        for (int i = 0; i < 2; i++) {
            MockHttpServletRequest req = new MockHttpServletRequest("POST", "/api/auth/login");
            req.setRemoteAddr("10.0.0.1");
            MockHttpServletResponse res = new MockHttpServletResponse();
            filter.doFilter(req, res, new MockFilterChain());
            assertEquals(200, res.getStatus());
        }

        MockHttpServletRequest blockedReq = new MockHttpServletRequest("POST", "/api/auth/login");
        blockedReq.setRemoteAddr("10.0.0.1");
        MockHttpServletResponse blockedRes = new MockHttpServletResponse();
        filter.doFilter(blockedReq, blockedRes, new MockFilterChain());
        assertEquals(429, blockedRes.getStatus());
        assertTrue(blockedRes.getContentAsString().contains("Rate limit exceeded"));
    }

    @Test
    void rateLimitFilterEvictsExpiredEntriesPreservesActiveAndFailsClosedUnderConcurrency() throws Exception {
        RateLimitFilter filter = new RateLimitFilter(new ObjectMapper().findAndRegisterModules());
        AtomicLong clock = new AtomicLong(1_000_000L);
        filter.setClockMillis(clock::get);
        ReflectionTestUtils.setField(filter, "enabled", true);
        ReflectionTestUtils.setField(filter, "authRequestsPerMinute", 20);
        ReflectionTestUtils.setField(filter, "queryRequestsPerMinute", 30);
        ReflectionTestUtils.setField(filter, "maxEntries", 5);

        // Concurrent requests from 20 distinct new client IPs -> strictly bounded <= 5, active entries preserved
        int threads = 20;
        ExecutorService pool = Executors.newFixedThreadPool(threads);
        CountDownLatch startGate = new CountDownLatch(1);
        List<Future<Integer>> futures = new ArrayList<>();
        for (int i = 0; i < threads; i++) {
            final String ip = "192.168.1." + i;
            futures.add(pool.submit(() -> {
                startGate.await();
                MockHttpServletRequest req = new MockHttpServletRequest("POST", "/api/auth/login");
                req.setRemoteAddr(ip);
                MockHttpServletResponse res = new MockHttpServletResponse();
                filter.doFilter(req, res, new MockFilterChain());
                return res.getStatus();
            }));
        }
        startGate.countDown();
        int allowed = 0;
        int rejected = 0;
        for (Future<Integer> f : futures) {
            int st = f.get();
            if (st == 200) allowed++;
            else if (st == 429) rejected++;
        }
        pool.shutdown();

        assertEquals(5, filter.getTrackedBucketCount());
        assertEquals(5, allowed);
        assertEquals(15, rejected);

        // Advance clock past 60s window so stale entries expire -> new IP can now be admitted
        clock.addAndGet(RateLimitFilter.WINDOW_MS + 1_000L);
        MockHttpServletRequest freshReq = new MockHttpServletRequest("POST", "/api/auth/login");
        freshReq.setRemoteAddr("10.9.9.9");
        MockHttpServletResponse freshRes = new MockHttpServletResponse();
        filter.doFilter(freshReq, freshRes, new MockFilterChain());
        assertEquals(200, freshRes.getStatus());
        assertTrue(filter.hasBucketForIp("auth", "10.9.9.9"));
        assertEquals(1, filter.getTrackedBucketCount());
    }

    @Test
    void correlationIdFilterEchoesHeader() throws Exception {
        CorrelationIdFilter filter = new CorrelationIdFilter();
        MockHttpServletRequest req = new MockHttpServletRequest("GET", "/api/health");
        req.addHeader("X-Correlation-ID", "corr-test-123");
        MockHttpServletResponse res = new MockHttpServletResponse();
        filter.doFilter(req, res, new MockFilterChain());
        assertEquals("corr-test-123", res.getHeader("X-Correlation-ID"));
    }

    @Test
    void healthControllerReadinessReturns503WhenDependenciesDown() throws Exception {
        PythonRagClient ragClient = mock(PythonRagClient.class);
        DataSource dataSource = mock(DataSource.class);
        Connection conn = mock(Connection.class);
        when(dataSource.getConnection()).thenReturn(conn);
        when(conn.isValid(2)).thenReturn(true);
        when(ragClient.isHealthy()).thenReturn(false);

        HealthController controller = new HealthController(ragClient, dataSource);
        assertEquals(200, controller.getHealth().getStatusCode().value());
        var readiness = controller.getReadiness();
        assertEquals(503, readiness.getStatusCode().value());
        assertEquals(false, readiness.getBody().get("ready"));

        when(ragClient.isHealthy()).thenReturn(true);
        when(ragClient.checkReadiness()).thenReturn(Map.of("ready", true));
        var readyResp = controller.getReadiness();
        assertEquals(200, readyResp.getStatusCode().value());
        assertEquals(true, readyResp.getBody().get("ready"));
    }
}

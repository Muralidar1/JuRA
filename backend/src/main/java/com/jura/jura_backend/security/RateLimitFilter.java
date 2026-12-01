package com.jura.jura_backend.security;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.jura.jura_backend.dto.error.ApiErrorResponse;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import lombok.RequiredArgsConstructor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.lang.NonNull;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;
import java.time.Instant;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.LongSupplier;

/**
 * Single-host fixed-window rate limiter for authentication and legal query endpoints.
 *
 * <p>Single-instance limitation: counters are stored in local JVM memory and are not shared
 * across multiple backend replicas.
 *
 * <p>Concurrency &amp; capacity guarantee: fast-path updates on existing keys use lock-free
 * {@link ConcurrentHashMap#computeIfPresent}. Capacity checks and new-key insertions are
 * serialized under {@code capacityLock} so {@code counters.size()} never exceeds
 * {@code maxEntries}, stale windows are evicted before rejecting, and active counters are
 * never arbitrarily evicted (new identities fail closed with 429 when full).
 */
@Component
@RequiredArgsConstructor
public class RateLimitFilter extends OncePerRequestFilter {

    static final long WINDOW_MS = 60_000L;

    private final ObjectMapper objectMapper;
    private final Map<String, WindowCounter> counters = new ConcurrentHashMap<>();
    private final Object capacityLock = new Object();
    private LongSupplier clockMillis = System::currentTimeMillis;

    @Value("${app.rate-limit.enabled:true}")
    private boolean enabled;

    @Value("${app.rate-limit.auth-requests-per-minute:20}")
    private int authRequestsPerMinute;

    @Value("${app.rate-limit.query-requests-per-minute:30}")
    private int queryRequestsPerMinute;

    @Value("${app.rate-limit.max-entries:10000}")
    private int maxEntries = 10_000;

    void setClockMillis(LongSupplier clockMillis) {
        this.clockMillis = clockMillis;
    }

    @Override
    protected void doFilterInternal(
            @NonNull HttpServletRequest request,
            @NonNull HttpServletResponse response,
            @NonNull FilterChain filterChain
    ) throws ServletException, IOException {
        if (!enabled) {
            filterChain.doFilter(request, response);
            return;
        }

        String uri = request.getRequestURI();
        String method = request.getMethod();
        int limit = resolveLimit(uri, method);
        if (limit <= 0) {
            filterChain.doFilter(request, response);
            return;
        }

        String bucketKey = resolveBucketKey(uri, request);
        long now = clockMillis.getAsLong();

        int count = incrementBucket(bucketKey, now);
        if (count < 0 || count > limit) {
            writeRateLimitedResponse(response, uri);
            return;
        }

        filterChain.doFilter(request, response);
    }

    private int incrementBucket(String bucketKey, long now) {
        int[] observed = new int[1];
        WindowCounter existingResult = counters.computeIfPresent(bucketKey, (k, existing) -> {
            if (now - existing.windowStartMs >= WINDOW_MS) {
                observed[0] = 1;
                return new WindowCounter(now, 1);
            }
            observed[0] = existing.count.incrementAndGet();
            return existing;
        });
        if (existingResult != null) {
            return observed[0];
        }

        synchronized (capacityLock) {
            WindowCounter raced = counters.computeIfPresent(bucketKey, (k, existing) -> {
                if (now - existing.windowStartMs >= WINDOW_MS) {
                    observed[0] = 1;
                    return new WindowCounter(now, 1);
                }
                observed[0] = existing.count.incrementAndGet();
                return existing;
            });
            if (raced != null) {
                return observed[0];
            }

            if (counters.size() >= maxEntries) {
                counters.entrySet().removeIf(entry -> now - entry.getValue().windowStartMs >= WINDOW_MS);
            }
            if (counters.size() >= maxEntries) {
                // Fail closed for new identities rather than evicting active rate-limit counters
                return -1;
            }
            counters.put(bucketKey, new WindowCounter(now, 1));
            return 1;
        }
    }

    private void writeRateLimitedResponse(HttpServletResponse response, String uri) throws IOException {
        response.setStatus(HttpStatus.TOO_MANY_REQUESTS.value());
        response.setContentType(MediaType.APPLICATION_JSON_VALUE);
        response.setHeader("Retry-After", "60");
        ApiErrorResponse error = ApiErrorResponse.builder()
                .timestamp(Instant.now())
                .status(HttpStatus.TOO_MANY_REQUESTS.value())
                .error(HttpStatus.TOO_MANY_REQUESTS.getReasonPhrase())
                .message("Rate limit exceeded. Please retry after 60 seconds.")
                .path(uri)
                .build();
        response.getWriter().write(objectMapper.writeValueAsString(error));
    }

    private int resolveLimit(String uri, String method) {
        if (uri.startsWith("/api/auth/")) {
            return authRequestsPerMinute;
        }
        if ("POST".equalsIgnoreCase(method)
                && (uri.equals("/api/queries") || uri.matches("^/api/chat/sessions/[^/]+/messages$"))) {
            return queryRequestsPerMinute;
        }
        return -1;
    }

    private String resolveBucketKey(String uri, HttpServletRequest request) {
        String category = uri.startsWith("/api/auth/") ? "auth" : "query";
        Authentication auth = SecurityContextHolder.getContext().getAuthentication();
        if ("query".equals(category) && auth != null && auth.isAuthenticated() && auth.getName() != null) {
            return category + ":user:" + auth.getName();
        }
        String clientIp = request.getRemoteAddr();
        return category + ":ip:" + (clientIp != null ? clientIp : "unknown");
    }

    int getTrackedBucketCount() {
        return counters.size();
    }

    boolean hasBucketForIp(String category, String ip) {
        return counters.containsKey(category + ":ip:" + ip);
    }

    private static final class WindowCounter {
        final long windowStartMs;
        final AtomicInteger count;

        WindowCounter(long windowStartMs, int initialCount) {
            this.windowStartMs = windowStartMs;
            this.count = new AtomicInteger(initialCount);
        }
    }
}

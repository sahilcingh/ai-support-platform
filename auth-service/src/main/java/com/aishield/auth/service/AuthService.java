package com.aishield.auth.service;
import com.aishield.auth.dto.*;
import com.aishield.auth.entity.Role;
import com.aishield.auth.entity.Tenant;
import com.aishield.auth.entity.User;
import com.aishield.auth.repository.TenantRepository;
import com.aishield.auth.repository.UserRepository;
import com.aishield.auth.security.JwtService;
import com.aishield.shared.exception.BusinessException;
import com.aishield.shared.exception.ResourceNotFoundException;
import io.jsonwebtoken.Claims;
import lombok.RequiredArgsConstructor;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import java.util.UUID;
import java.util.concurrent.TimeUnit;
@Service
@RequiredArgsConstructor
public class AuthService {
    private final TenantRepository tenantRepository;
    private final UserRepository userRepository;
    private final JwtService jwtService;
    private final PasswordEncoder passwordEncoder;
    private final StringRedisTemplate redisTemplate;
    @Transactional
    public AuthResponse register(RegisterRequest request) {
        if (tenantRepository.existsBySlug(request.getSlug())) {
            throw new BusinessException("Slug '" + request.getSlug() + "' is already taken");
        }
        if (tenantRepository.existsByName(request.getTenantName())) {
            throw new BusinessException("Tenant '" + request.getTenantName() + "' already exists");
        }
        Tenant tenant = Tenant.builder()
                .name(request.getTenantName())
                .slug(request.getSlug())
                .build();
        tenant = tenantRepository.save(tenant);
        User admin = User.builder()
                .email(request.getEmail())
                .password(passwordEncoder.encode(request.getPassword()))
                .role(Role.TENANT_ADMIN)
                .tenant(tenant)
                .build();
        userRepository.save(admin);
        return buildAuthResponse(admin, tenant);
    }
    public AuthResponse login(LoginRequest request) {
        Tenant tenant = tenantRepository.findBySlug(request.getSlug())
                .orElseThrow(() -> new ResourceNotFoundException("Tenant", request.getSlug()));
        User user = userRepository.findByEmailAndTenant(request.getEmail(), tenant)
                .orElseThrow(() -> new ResourceNotFoundException("User", request.getEmail()));
        if (!user.isEnabled()) {
            throw new BusinessException("Account is disabled");
        }
        if (!passwordEncoder.matches(request.getPassword(), user.getPassword())) {
            throw new BusinessException("Invalid credentials");
        }
        return buildAuthResponse(user, tenant);
    }
    public AuthResponse refresh(RefreshTokenRequest request) {
        String token = request.getRefreshToken();
        if (!jwtService.isTokenValid(token)) {
            throw new BusinessException("Invalid or expired refresh token");
        }
        String type = jwtService.extractClaim(token, c -> c.get("type", String.class));
        if (!"refresh".equals(type)) {
            throw new BusinessException("Not a refresh token");
        }
        String userId = jwtService.extractUserId(token);
        User user = userRepository.findById(UUID.fromString(userId))
                .orElseThrow(() -> new ResourceNotFoundException("User", userId));
        String newAccessToken = jwtService.generateAccessToken(
                user.getId(), user.getEmail(), user.getRole(), user.getTenant().getId());
        return AuthResponse.builder()
                .accessToken(newAccessToken)
                .refreshToken(token)
                .tokenType("Bearer")
                .email(user.getEmail())
                .role(user.getRole().name())
                .tenantSlug(user.getTenant().getSlug())
                .build();
    }
    public void logout(String authHeader) {
        String token = authHeader.substring(7);
        Claims claims = jwtService.extractAllClaims(token);
        long ttl = claims.getExpiration().getTime() - System.currentTimeMillis();
        if (ttl > 0) {
            redisTemplate.opsForValue().set(
                    "blocklist:" + token, "true", ttl, TimeUnit.MILLISECONDS);
        }
    }
    private AuthResponse buildAuthResponse(User user, Tenant tenant) {
        String accessToken = jwtService.generateAccessToken(
                user.getId(), user.getEmail(), user.getRole(), tenant.getId());
        String refreshToken = jwtService.generateRefreshToken(
                user.getId(), tenant.getId());
        return AuthResponse.builder()
                .accessToken(accessToken)
                .refreshToken(refreshToken)
                .tokenType("Bearer")
                .email(user.getEmail())
                .role(user.getRole().name())
                .tenantSlug(tenant.getSlug())
                .build();
    }
}
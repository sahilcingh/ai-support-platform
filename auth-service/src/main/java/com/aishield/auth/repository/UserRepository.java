package com.aishield.auth.repository;
import com.aishield.auth.entity.User;
import com.aishield.auth.entity.Tenant;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;
import java.util.Optional;
import java.util.UUID;
@Repository
public interface UserRepository extends JpaRepository<User, UUID> {
    Optional<User> findByEmailAndTenant(String email, Tenant tenant);
    boolean existsByEmailAndTenant(String email, Tenant tenant);
}
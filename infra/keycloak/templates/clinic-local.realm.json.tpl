{
  "realm": "clinic-local",
  "enabled": true,
  "displayName": "Clinic Desk",
  "sslRequired": "external",
  "registrationAllowed": true,
  "loginWithEmailAllowed": false,
  "duplicateEmailsAllowed": false,
  "resetPasswordAllowed": false,
  "defaultSignatureAlgorithm": "RS256",
  "ssoSessionIdleTimeout": 900,
  "ssoSessionMaxLifespan": 28800,
  "clients": [
    {
      "clientId": "clinic-web",
      "name": "Clinic Staff Web (Local Dev)",
      "enabled": true,
      "protocol": "openid-connect",
      "publicClient": false,
      "secret": "__CLINIC_CLIENT_SECRET__",
      "standardFlowEnabled": true,
      "implicitFlowEnabled": false,
      "directAccessGrantsEnabled": false,
      "serviceAccountsEnabled": false,
      "redirectUris": [
        "http://localhost:3000/api/v1/auth/callback"
      ],
      "webOrigins": [
        "http://localhost:3000"
      ],
      "attributes": {
        "pkce.code.challenge.method": "S256",
        "post.logout.redirect.uris": "http://localhost:3000/en"
      },
      "defaultClientScopes": [
        "basic"
      ],
      "protocolMappers": [
        {
          "name": "Authentication methods",
          "protocol": "openid-connect",
          "protocolMapper": "oidc-amr-mapper",
          "config": {
            "id.token.claim": "true",
            "access.token.claim": "false"
          }
        }
      ],
      "optionalClientScopes": [
        "desk-passkey",
        "desk-password",
        "desk-otp",
        "desk-continue"
      ]
    }
  ],
  "users": [
    {
      "id": "20000000-0000-4000-8000-000000000001",
      "username": "owner.sunrise",
      "email": "owner.sunrise@clinic.invalid",
      "emailVerified": true,
      "firstName": "Sunrise",
      "lastName": "Owner",
      "enabled": true,
      "credentials": [
        {
          "type": "password",
          "value": "__DEMO_USER_PASSWORD__",
          "temporary": false
        }
      ],
      "realmRoles": [
        "passkey-required"
      ],
      "requiredActions": [
        "webauthn-register-passwordless"
      ]
    },
    {
      "id": "20000000-0000-4000-8000-000000000002",
      "username": "owner.harbor",
      "email": "owner.harbor@clinic.invalid",
      "emailVerified": true,
      "firstName": "Harbor",
      "lastName": "Owner",
      "enabled": true,
      "credentials": [
        {
          "type": "password",
          "value": "__DEMO_USER_PASSWORD__",
          "temporary": false
        }
      ],
      "realmRoles": [
        "passkey-required"
      ],
      "requiredActions": [
        "webauthn-register-passwordless"
      ]
    },
    {
      "id": "20000000-0000-4000-8000-000000000011",
      "username": "reception.sunrise",
      "email": "reception.sunrise@clinic.invalid",
      "emailVerified": true,
      "firstName": "Sunrise",
      "lastName": "Reception",
      "enabled": true,
      "credentials": [
        {
          "type": "password",
          "value": "__DEMO_USER_PASSWORD__",
          "temporary": false
        }
      ]
    },
    {
      "id": "20000000-0000-4000-8000-000000000012",
      "username": "reception.harbor",
      "email": "reception.harbor@clinic.invalid",
      "emailVerified": true,
      "firstName": "Harbor",
      "lastName": "Reception",
      "enabled": true,
      "credentials": [
        {
          "type": "password",
          "value": "__DEMO_USER_PASSWORD__",
          "temporary": false
        }
      ]
    },
    {
      "id": "20000000-0000-4000-8000-000000000101",
      "username": "doctor.01",
      "email": "doctor.01@clinic.invalid",
      "emailVerified": true,
      "firstName": "Asha",
      "lastName": "Rao",
      "enabled": true,
      "credentials": [
        {
          "type": "password",
          "value": "__DEMO_USER_PASSWORD__",
          "temporary": false
        }
      ]
    },
    {
      "id": "20000000-0000-4000-8000-000000000102",
      "username": "doctor.02",
      "email": "doctor.02@clinic.invalid",
      "emailVerified": true,
      "firstName": "Vikram",
      "lastName": "Nair",
      "enabled": true,
      "credentials": [
        {
          "type": "password",
          "value": "__DEMO_USER_PASSWORD__",
          "temporary": false
        }
      ]
    },
    {
      "id": "20000000-0000-4000-8000-000000000103",
      "username": "doctor.03",
      "email": "doctor.03@clinic.invalid",
      "emailVerified": true,
      "firstName": "Meera",
      "lastName": "Iyer",
      "enabled": true,
      "credentials": [
        {
          "type": "password",
          "value": "__DEMO_USER_PASSWORD__",
          "temporary": false
        }
      ]
    },
    {
      "id": "20000000-0000-4000-8000-000000000104",
      "username": "doctor.04",
      "email": "doctor.04@clinic.invalid",
      "emailVerified": true,
      "firstName": "Rohan",
      "lastName": "Desai",
      "enabled": true,
      "credentials": [
        {
          "type": "password",
          "value": "__DEMO_USER_PASSWORD__",
          "temporary": false
        }
      ]
    },
    {
      "id": "20000000-0000-4000-8000-000000000105",
      "username": "doctor.05",
      "email": "doctor.05@clinic.invalid",
      "emailVerified": true,
      "firstName": "Kavita",
      "lastName": "Sen",
      "enabled": true,
      "credentials": [
        {
          "type": "password",
          "value": "__DEMO_USER_PASSWORD__",
          "temporary": false
        }
      ]
    },
    {
      "id": "20000000-0000-4000-8000-000000000106",
      "username": "doctor.06",
      "email": "doctor.06@clinic.invalid",
      "emailVerified": true,
      "firstName": "Arjun",
      "lastName": "Mehta",
      "enabled": true,
      "credentials": [
        {
          "type": "password",
          "value": "__DEMO_USER_PASSWORD__",
          "temporary": false
        }
      ]
    },
    {
      "id": "20000000-0000-4000-8000-000000000107",
      "username": "doctor.07",
      "email": "doctor.07@clinic.invalid",
      "emailVerified": true,
      "firstName": "Neha",
      "lastName": "Kapoor",
      "enabled": true,
      "credentials": [
        {
          "type": "password",
          "value": "__DEMO_USER_PASSWORD__",
          "temporary": false
        }
      ]
    },
    {
      "id": "20000000-0000-4000-8000-000000000108",
      "username": "doctor.08",
      "email": "doctor.08@clinic.invalid",
      "emailVerified": true,
      "firstName": "Siddharth",
      "lastName": "Bose",
      "enabled": true,
      "credentials": [
        {
          "type": "password",
          "value": "__DEMO_USER_PASSWORD__",
          "temporary": false
        }
      ]
    },
    {
      "id": "20000000-0000-4000-8000-000000000109",
      "username": "doctor.09",
      "email": "doctor.09@clinic.invalid",
      "emailVerified": true,
      "firstName": "Priya",
      "lastName": "Menon",
      "enabled": true,
      "credentials": [
        {
          "type": "password",
          "value": "__DEMO_USER_PASSWORD__",
          "temporary": false
        }
      ]
    },
    {
      "id": "20000000-0000-4000-8000-000000000110",
      "username": "doctor.10",
      "email": "doctor.10@clinic.invalid",
      "emailVerified": true,
      "firstName": "Karan",
      "lastName": "Verma",
      "enabled": true,
      "credentials": [
        {
          "type": "password",
          "value": "__DEMO_USER_PASSWORD__",
          "temporary": false
        }
      ]
    }
  ],
  "webAuthnPolicyUserVerificationRequirement": "required",
  "webAuthnPolicyRpId": "localhost",
  "browserFlow": "Clinic sign in",
  "authenticatorConfig": [
    {
      "alias": "pwd",
      "config": {
        "default.reference.value": "pwd",
        "default.reference.maxAge": "300"
      }
    },
    {
      "alias": "passkey",
      "config": {
        "default.reference.value": "passkey",
        "default.reference.maxAge": "300"
      }
    },
    {
      "alias": "otp",
      "config": {
        "default.reference.value": "otp",
        "default.reference.maxAge": "300"
      }
    },
    {
      "alias": "desk-passkey",
      "config": {
        "client_scope": "desk-passkey",
        "negate": "false"
      }
    },
    {
      "alias": "desk-password",
      "config": {
        "client_scope": "desk-password",
        "negate": "false"
      }
    },
    {
      "alias": "desk-otp",
      "config": {
        "client_scope": "desk-otp",
        "negate": "false"
      }
    },
    {
      "alias": "privileged",
      "config": {
        "condUserRole": "passkey-required",
        "negate": "false"
      }
    },
    {
      "alias": "ordinary",
      "config": {
        "condUserRole": "passkey-required",
        "negate": "true"
      }
    },
    {
      "alias": "desk-continue",
      "config": {
        "client_scope": "desk-continue",
        "negate": "false"
      }
    }
  ],
  "authenticationFlows": [
    {
      "alias": "Clinic sign in",
      "providerId": "basic-flow",
      "topLevel": true,
      "builtIn": false,
      "authenticationExecutions": [
        {
          "flowAlias": "desk-passkey",
          "authenticatorFlow": true,
          "requirement": "CONDITIONAL",
          "priority": 10
        },
        {
          "flowAlias": "desk-password",
          "authenticatorFlow": true,
          "requirement": "CONDITIONAL",
          "priority": 20
        },
        {
          "flowAlias": "desk-otp",
          "authenticatorFlow": true,
          "requirement": "CONDITIONAL",
          "priority": 30
        },
        {
          "flowAlias": "desk-continue",
          "authenticatorFlow": true,
          "requirement": "CONDITIONAL",
          "priority": 40
        }
      ]
    },
    {
      "alias": "desk-passkey",
      "providerId": "basic-flow",
      "topLevel": false,
      "builtIn": false,
      "authenticationExecutions": [
        {
          "authenticator": "conditional-client-scope",
          "authenticatorConfig": "desk-passkey",
          "authenticatorFlow": false,
          "requirement": "REQUIRED",
          "priority": 10,
          "userSetupAllowed": true
        },
        {
          "authenticator": "webauthn-authenticator-passwordless",
          "authenticatorConfig": "passkey",
          "authenticatorFlow": false,
          "requirement": "REQUIRED",
          "priority": 20,
          "userSetupAllowed": true
        }
      ]
    },
    {
      "alias": "desk-password",
      "providerId": "basic-flow",
      "topLevel": false,
      "builtIn": false,
      "authenticationExecutions": [
        {
          "authenticator": "conditional-client-scope",
          "authenticatorConfig": "desk-password",
          "authenticatorFlow": false,
          "requirement": "REQUIRED",
          "priority": 10,
          "userSetupAllowed": true
        },
        {
          "authenticator": "auth-username-password-form",
          "authenticatorConfig": "pwd",
          "authenticatorFlow": false,
          "requirement": "REQUIRED",
          "priority": 20,
          "userSetupAllowed": true
        },
        {
          "flowAlias": "Verify existing key",
          "authenticatorFlow": true,
          "requirement": "CONDITIONAL",
          "priority": 30
        },
        {
          "flowAlias": "Staff password and key",
          "authenticatorFlow": true,
          "requirement": "CONDITIONAL",
          "priority": 40
        }
      ]
    },
    {
      "alias": "desk-otp",
      "providerId": "basic-flow",
      "topLevel": false,
      "builtIn": false,
      "authenticationExecutions": [
        {
          "authenticator": "conditional-client-scope",
          "authenticatorConfig": "desk-otp",
          "authenticatorFlow": false,
          "requirement": "REQUIRED",
          "priority": 10,
          "userSetupAllowed": true
        },
        {
          "authenticator": "auth-username-password-form",
          "authenticatorConfig": "pwd",
          "authenticatorFlow": false,
          "requirement": "REQUIRED",
          "priority": 20,
          "userSetupAllowed": true
        },
        {
          "authenticator": "auth-otp-form",
          "authenticatorConfig": "otp",
          "authenticatorFlow": false,
          "requirement": "REQUIRED",
          "priority": 30,
          "userSetupAllowed": true
        },
        {
          "flowAlias": "Reject privileged OTP",
          "authenticatorFlow": true,
          "requirement": "CONDITIONAL",
          "priority": 25
        }
      ]
    },
    {
      "alias": "Verify existing key",
      "providerId": "basic-flow",
      "topLevel": false,
      "builtIn": false,
      "authenticationExecutions": [
        {
          "authenticator": "conditional-user-role",
          "authenticatorConfig": "privileged",
          "authenticatorFlow": false,
          "requirement": "REQUIRED",
          "priority": 5
        },
        {
          "authenticator": "conditional-user-configured",
          "authenticatorFlow": false,
          "requirement": "REQUIRED",
          "priority": 10
        },
        {
          "authenticator": "webauthn-authenticator-passwordless",
          "authenticatorConfig": "passkey",
          "authenticatorFlow": false,
          "requirement": "REQUIRED",
          "priority": 30,
          "userSetupAllowed": true
        }
      ]
    },
    {
      "alias": "Reject privileged OTP",
      "providerId": "basic-flow",
      "topLevel": false,
      "builtIn": false,
      "authenticationExecutions": [
        {
          "authenticator": "conditional-user-role",
          "authenticatorFlow": false,
          "requirement": "REQUIRED",
          "priority": 10,
          "authenticatorConfig": "privileged"
        },
        {
          "authenticator": "deny-access-authenticator",
          "authenticatorFlow": false,
          "requirement": "REQUIRED",
          "priority": 20
        }
      ]
    },
    {
      "alias": "Staff password and key",
      "providerId": "basic-flow",
      "topLevel": false,
      "builtIn": false,
      "authenticationExecutions": [
        {
          "authenticator": "conditional-user-role",
          "authenticatorConfig": "ordinary",
          "authenticatorFlow": false,
          "requirement": "REQUIRED",
          "priority": 10
        },
        {
          "authenticator": "webauthn-authenticator-passwordless",
          "authenticatorConfig": "passkey",
          "authenticatorFlow": false,
          "requirement": "REQUIRED",
          "priority": 30,
          "userSetupAllowed": true
        }
      ]
    },
    {
      "alias": "desk-continue",
      "providerId": "basic-flow",
      "topLevel": false,
      "builtIn": false,
      "authenticationExecutions": [
        {
          "authenticator": "conditional-client-scope",
          "authenticatorConfig": "desk-continue",
          "authenticatorFlow": false,
          "requirement": "REQUIRED",
          "priority": 10,
          "userSetupAllowed": true
        },
        {
          "authenticator": "auth-username-password-form",
          "authenticatorConfig": "pwd",
          "authenticatorFlow": false,
          "requirement": "REQUIRED",
          "priority": 20,
          "userSetupAllowed": true
        },
        {
          "flowAlias": "Owner challenge",
          "authenticatorFlow": true,
          "requirement": "CONDITIONAL",
          "priority": 30
        },
        {
          "flowAlias": "Staff challenge",
          "authenticatorFlow": true,
          "requirement": "CONDITIONAL",
          "priority": 40
        }
      ]
    },
    {
      "alias": "Owner challenge",
      "providerId": "basic-flow",
      "topLevel": false,
      "builtIn": false,
      "authenticationExecutions": [
        {
          "authenticator": "conditional-user-role",
          "authenticatorConfig": "privileged",
          "authenticatorFlow": false,
          "requirement": "REQUIRED",
          "priority": 5
        },
        {
          "authenticator": "conditional-user-configured",
          "authenticatorFlow": false,
          "requirement": "REQUIRED",
          "priority": 10
        },
        {
          "authenticator": "webauthn-authenticator-passwordless",
          "authenticatorConfig": "passkey",
          "authenticatorFlow": false,
          "requirement": "REQUIRED",
          "priority": 30,
          "userSetupAllowed": true
        }
      ]
    },
    {
      "alias": "Staff challenge",
      "providerId": "basic-flow",
      "topLevel": false,
      "builtIn": false,
      "authenticationExecutions": [
        {
          "authenticator": "conditional-user-role",
          "authenticatorConfig": "ordinary",
          "authenticatorFlow": false,
          "requirement": "REQUIRED",
          "priority": 10
        },
        {
          "authenticator": "auth-otp-form",
          "authenticatorConfig": "otp",
          "authenticatorFlow": false,
          "requirement": "REQUIRED",
          "priority": 30,
          "userSetupAllowed": true
        }
      ]
    }
  ],
  "loginTheme": "clinic",
  "webAuthnPolicyPasswordlessRpId": "localhost",
  "webAuthnPolicyPasswordlessRpEntityName": "Clinic Desk",
  "webAuthnPolicyPasswordlessResidentKey": "required",
  "webAuthnPolicyPasswordlessUserVerificationRequirement": "required",
  "clientScopes": [
    {
      "name": "desk-passkey",
      "protocol": "openid-connect",
      "attributes": {
        "include.in.token.scope": "true"
      }
    },
    {
      "name": "desk-password",
      "protocol": "openid-connect",
      "attributes": {
        "include.in.token.scope": "true"
      }
    },
    {
      "name": "desk-otp",
      "protocol": "openid-connect",
      "attributes": {
        "include.in.token.scope": "true"
      }
    },
    {
      "name": "basic",
      "protocol": "openid-connect",
      "protocolMappers": [
        {
          "name": "auth_time",
          "protocol": "openid-connect",
          "protocolMapper": "oidc-usersessionmodel-note-mapper",
          "config": {
            "user.session.note": "AUTH_TIME",
            "id.token.claim": "true",
            "claim.name": "auth_time",
            "jsonType.label": "long"
          }
        },
        {
          "name": "sub",
          "protocol": "openid-connect",
          "protocolMapper": "oidc-sub-mapper",
          "config": {
            "access.token.claim": "true",
            "introspection.token.claim": "true"
          }
        }
      ]
    },
    {
      "name": "desk-continue",
      "protocol": "openid-connect",
      "attributes": {
        "include.in.token.scope": "true"
      }
    }
  ],
  "roles": {
    "realm": [
      {
        "name": "passkey-required"
      }
    ]
  }
}

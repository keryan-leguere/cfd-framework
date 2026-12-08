C----------------------------------------------------------------------
C     AERO_MODELE.F -- modele aerodynamique factice, quatre phases
C
C     Une seule unite de programme, quatre points d'entree (ENTRY) :
C
C       CALL AERINI(XREF, YREF, ZREF, LREF)
C            initialisation : constantes du calcul, controle des tables.
C            A appeler avant tout calcul ; un rappel remplace les
C            constantes precedentes. Pas de code de retour : une
C            initialisation refusee laisse le modele non initialise,
C            et AERCAL rend alors IERR = 1.
C
C       CALL AERCFG(BIAICX)
C            configuration : biais ajoute a CX (0 tant que AERCFG
C            n'a pas ete appele). Pas de code de retour.
C
C       CALL AERDSP(BCX, FCX, FCY, BCZ, FCZ, FCL, BCM, FCM, BCN, FCN,
C                   FDCXP, FDCMG)
C            dispersions : biais (B..) et facteurs d'echelle (F..)
C            DEJA TIRES par l'appelant (le modele ne tire rien).
C            Neutre (B = 0, F = 1) tant que AERDSP n'a pas ete
C            appele. Pas de code de retour.
C
C       CALL AERCAL(MACH, ALPHA, BETA, XG, YG, ZG, IPROPU, DM, DN,
C                   CX, CY, CZ, CL, CM, CN, IERR)
C            calcul des 6 coefficients en un point de vol.
C
C     Entrees de AERINI
C       XREF, YREF, ZREF  point de reference des moments des tables,
C                         axes corps FRD                         (m)
C       LREF              longueur de reference des moments       (m)
C     Entree de AERCFG
C       BIAICX            biais additif sur CX, applique apres la
C                         propulsion et avant le transport          (-)
C     Entrees de AERDSP (convention lineaire : c' = B + F * c)
C       BCX, FCX    CX de la table de base        biais et facteur
C       FCY         CY de la table de base        facteur seul
C       BCZ, FCZ    CZ de la table de base        biais et facteur
C       FCL         CL de la table de base        facteur seul
C       BCM, FCM    CM de la table de base        biais et facteur
C       BCN, FCN    CN de la table de base        biais et facteur
C       FDCXP       increment propulsif de CX     facteur seul
C       FDCMG       increment de CM des gouvernes facteur seul
C     Chaque valeur est dispersee juste apres sa sonde VALID_TAB_*
C     (valeur lue dans la table). Autour de la dispersion, deux
C     sondes (COMMON /PRBDSP/) : VALID_DSP_*_NOM, la valeur nominale
C     juste avant (ici egale a la table ; un autre code peut la
C     transformer entre les deux), puis VALID_DSP_*, la valeur
C     dispersee, qui entre dans la reconstruction (increments,
C     biais, transport).
C     Entrees de AERCAL
C       MACH        nombre de Mach                              (-)
C       ALPHA       incidence                                   (deg)
C       BETA        derapage                                    (deg)
C       XG, YG, ZG  centre de gravite, axes corps FRD            (m)
C       IPROPU      0 propulsion eteinte, 1 allumee              (-)
C       DM, DN      braquages de tangage et de lacet             (deg)
C     Sorties de AERCAL
C       CX, CY, CZ  coefficients de force, axes corps FRD
C       CL, CM, CN  coefficients de moment au centre de gravite,
C                   adimensionnes par LREF
C       IERR        0  calcul nominal
C                   1  modele non initialise : AERINI pas appele,
C                      ou refuse (grille non strictement croissante,
C                      table N/TX/T mal dimensionnee, LREF <= 0)
C                                                    (sorties = 0)
C                   2  point hors des tables : sorties calculees
C                      selon la consigne de chaque axe (ci-dessous)
C                   3  IPROPU ni 0 ni 1               (sorties = 0)
C     Consignes hors grille (aero_interp.f, ISATU / IEXTR) :
C       Mach, braquages DM et DN, propulsion   saturation au bord
C       alpha, beta, alphaT, |beta|            extrapolation lineaire
C       phiA                                   saturation (jamais hors
C                                              de [-180, 180] : atan2)
C     alphaT ne peut pas sortir par le bas (acos >= 0), |beta| non
C     plus (la grille de TDCXB commence a 0).
C     Deux tables a lecture indirecte : TDCZR est tabulee en alpha en
C     RADIANS (lue avec ALPHA / DEG) ; TDCXB en |beta| (lue avec
C     ABS(BETA), meme valeur pour +beta et -beta).
C     Une table lue sous condition : TDCXB, seulement pour
C     MACH > MDCXB (0.8) ; en dessous l'increment vaut 0 et sa sonde
C     n'est pas ecrite.
C     Une table au format N/TX/T (aero_dim.inc) : TDCMG, 5D, lue par
C     INTETX (aero_interp.f).
C
C     Les variables locales en SAVE gardent leur valeur d'un appel a
C     l'autre : c'est ce qui lie les phases.
C
C     Les lignes "Cf2py" sont des commentaires pour un compilateur
C     Fortran ; f2py les lit pour savoir quels arguments sont des
C     entrees et lesquels des sorties (fonctions Python rendues :
C     aerini(xref, yref, zref, lref), aercfg(biaicx), aerdsp(...),
C     cx, cy, cz, cl, cm, cn, ierr = aercal(mach, ..., dn)).
C
C     Sondes de validation : chaque valeur lue dans une table est
C     recopiee dans COMMON /PROBE/ (aero_probe.inc) juste apres sa
C     lecture, sous le nom VALID_TAB_<TABLE> ; dans COMMON /PRBDSP/,
C     la valeur juste avant dispersion (VALID_DSP_<TABLE>_NOM) puis
C     la valeur dispersee (VALID_DSP_<TABLE>).
C----------------------------------------------------------------------
      SUBROUTINE AERO
      IMPLICIT NONE
      INCLUDE 'aero_dim.inc'
      INCLUDE 'aero_probe.inc'
C
C     Arguments des points d'entree
      INTEGER IERR, IPROPU
      DOUBLE PRECISION XREF, YREF, ZREF, LREF, BIAICX
      DOUBLE PRECISION BCX, FCX, FCY, BCZ, FCZ, FCL, BCM, FCM, BCN, FCN
      DOUBLE PRECISION FDCXP, FDCMG
      DOUBLE PRECISION MACH, ALPHA, BETA, XG, YG, ZG, DM, DN
      DOUBLE PRECISION CX, CY, CZ, CL, CM, CN
C
C     Etat conserve entre les phases
      LOGICAL INIT
      DOUBLE PRECISION SXREF, SYREF, SZREF, ULREF, SBIACX
      SAVE INIT, SXREF, SYREF, SZREF, ULREF, SBIACX
      DOUBLE PRECISION SBCX, SFCX, SFCY, SBCZ, SFCZ, SFCL
      DOUBLE PRECISION SBCM, SFCM, SBCN, SFCN, SFDCXP, SFDCMG
      SAVE SBCX, SFCX, SFCY, SBCZ, SFCZ, SFCL
      SAVE SBCM, SFCM, SBCN, SFCN, SFDCXP, SFDCMG
C
C     Locales
      INTEGER IS, ISAT
      DOUBLE PRECISION RX, RY, RZ, DCMG, DCZR, DCXB, DCXP, VG(5)
      INTEGER IEXG(5)
      DOUBLE PRECISION DEG, ARAD, BRAD, CALFT, ALFT, PHIA
      PARAMETER (DEG = 57.295779513082321D0)
      LOGICAL CROISS, CROISL
C
C     Fonctions
      DOUBLE PRECISION INTE1D, INTE2D, INTETX
      EXTERNAL INTE1D, INTE2D, INTETX
      INTEGER K
C     Force l'edition de liens du BLOCK DATA (sinon les tables
C     restent a zero quand le modele est pris dans une bibliotheque)
      EXTERNAL AERTBD
C
      DATA INIT / .FALSE. /
C     Consignes de la table des gouvernes : Mach, alphaT, phiA, DM, DN
      DATA IEXG / ISATU, IEXTR, ISATU, ISATU, ISATU /
      DATA SXREF, SYREF, SZREF, ULREF, SBIACX / 5 * 0.0D0 /
C     Dispersions neutres par defaut
      DATA SBCX, SBCZ, SBCM, SBCN / 4 * 0.0D0 /
      DATA SFCX, SFCY, SFCZ, SFCL, SFCM, SFCN / 6 * 1.0D0 /
      DATA SFDCXP, SFDCMG / 2 * 1.0D0 /
C
C     Appel direct de AERO : sans objet
      WRITE (*, '(A)') ' AERO : appeler AERINI, AERCFG puis AERCAL'
      RETURN
C
C======================================================================
C     Phase 1 : initialisation
C======================================================================
      ENTRY AERINI(XREF, YREF, ZREF, LREF)
Cf2py intent(in) XREF, YREF, ZREF, LREF
C
      INIT = .FALSE.
      IF (.NOT. CROISS(TMACH,  NM)) RETURN
      IF (.NOT. CROISS(TALPHA, NA)) RETURN
      IF (.NOT. CROISS(TBETA,  NB)) RETURN
      IF (.NOT. CROISS(TMACHP, NP)) RETURN
      IF (.NOT. CROISS(TALFR,  NAR)) RETURN
      IF (.NOT. CROISS(TABETA, NBA)) RETURN
C     Table N/TX/T : chaque parametre a le nombre de points declare
C     pour TDCMG, et sa grille (premiers points de la ligne de TXDCMG)
C     est strictement croissante
      IF (NTDCMG(1) .NE. NMG .OR. NTDCMG(2) .NE. NAT .OR.
     &    NTDCMG(3) .NE. NPH .OR. NTDCMG(4) .NE. NDM .OR.
     &    NTDCMG(5) .NE. NDN) RETURN
      DO 10 K = 1, 5
         IF (NTDCMG(K) .GT. NXGMAX) RETURN
         IF (.NOT. CROISL(TXDCMG, 5, K, NTDCMG(K))) RETURN
   10 CONTINUE
      IF (LREF .LE. 0.0D0) RETURN
      SXREF = XREF
      SYREF = YREF
      SZREF = ZREF
      ULREF = 1.0D0 / LREF
      INIT  = .TRUE.
      RETURN
C
C======================================================================
C     Phase 2 : configuration
C======================================================================
      ENTRY AERCFG(BIAICX)
Cf2py intent(in) BIAICX
C
      SBIACX = BIAICX
      RETURN
C
C======================================================================
C     Phase 3 : dispersions (biais et facteurs deja tires)
C======================================================================
      ENTRY AERDSP(BCX, FCX, FCY, BCZ, FCZ, FCL, BCM, FCM, BCN, FCN,
     &             FDCXP, FDCMG)
Cf2py intent(in) BCX, FCX, FCY, BCZ, FCZ, FCL, BCM, FCM, BCN, FCN
Cf2py intent(in) FDCXP, FDCMG
C
      SBCX = BCX
      SFCX = FCX
      SFCY = FCY
      SBCZ = BCZ
      SFCZ = FCZ
      SFCL = FCL
      SBCM = BCM
      SFCM = FCM
      SBCN = BCN
      SFCN = FCN
      SFDCXP = FDCXP
      SFDCMG = FDCMG
      RETURN
C
C======================================================================
C     Phase 4 : calcul
C======================================================================
      ENTRY AERCAL(MACH, ALPHA, BETA, XG, YG, ZG, IPROPU, DM, DN,
     &             CX, CY, CZ, CL, CM, CN, IERR)
Cf2py intent(in) MACH, ALPHA, BETA, XG, YG, ZG, IPROPU, DM, DN
Cf2py intent(out) CX, CY, CZ, CL, CM, CN, IERR
C
      CX = 0.0D0
      CY = 0.0D0
      CZ = 0.0D0
      CL = 0.0D0
      CM = 0.0D0
      CN = 0.0D0
      IF (.NOT. INIT) THEN
         IERR = 1
         RETURN
      END IF
      IF (IPROPU .NE. 0 .AND. IPROPU .NE. 1) THEN
         IERR = 3
         RETURN
      END IF
C
C     1. Coefficients au point de reference, chacun disperse juste
C        apres sa sonde : c' = B + F * c (AERDSP)
      ISAT = 0
      CX = INTE2D(TMACH, NM, ISATU, TALPHA, NA, IEXTR, TCX, NM,
     &            MACH, ALPHA, IS)
      VALID_TAB_CX = CX
      VALID_DSP_CX_NOM = CX
      CX = SBCX + SFCX * CX
      VALID_DSP_CX = CX
      ISAT = MAX(ISAT, IS)
      CZ = INTE2D(TMACH, NM, ISATU, TALPHA, NA, IEXTR, TCZ, NM,
     &            MACH, ALPHA, IS)
      VALID_TAB_CZ = CZ
      VALID_DSP_CZ_NOM = CZ
      CZ = SBCZ + SFCZ * CZ
      VALID_DSP_CZ = CZ
      ISAT = MAX(ISAT, IS)
      CM = INTE2D(TMACH, NM, ISATU, TALPHA, NA, IEXTR, TCM, NM,
     &            MACH, ALPHA, IS)
      VALID_TAB_CM = CM
      VALID_DSP_CM_NOM = CM
      CM = SBCM + SFCM * CM
      VALID_DSP_CM = CM
      ISAT = MAX(ISAT, IS)
      CY = INTE2D(TMACH, NM, ISATU, TBETA,  NB, IEXTR, TCY, NM,
     &            MACH, BETA,  IS)
      VALID_TAB_CY = CY
      VALID_DSP_CY_NOM = CY
      CY = SFCY * CY
      VALID_DSP_CY = CY
      ISAT = MAX(ISAT, IS)
      CL = INTE2D(TMACH, NM, ISATU, TBETA,  NB, IEXTR, TCL, NM,
     &            MACH, BETA,  IS)
      VALID_TAB_CL = CL
      VALID_DSP_CL_NOM = CL
      CL = SFCL * CL
      VALID_DSP_CL = CL
      ISAT = MAX(ISAT, IS)
      CN = INTE2D(TMACH, NM, ISATU, TBETA,  NB, IEXTR, TCN, NM,
     &            MACH, BETA,  IS)
      VALID_TAB_CN = CN
      VALID_DSP_CN_NOM = CN
      CN = SBCN + SFCN * CN
      VALID_DSP_CN = CN
      ISAT = MAX(ISAT, IS)
C
C     1b. Increment de CZ de la voilure : table en RADIANS, l'angle
C         recu en degres est converti avant la lecture
      ARAD = ALPHA / DEG
      DCZR = INTE2D(TMACH, NM, ISATU, TALFR, NAR, IEXTR, TDCZR, NM,
     &              MACH, ARAD, IS)
      VALID_TAB_DCZR = DCZR
      ISAT = MAX(ISAT, IS)
      CZ = CZ + DCZR
C
C     1c. Increment de CX en derapage : table en |beta|, symetrique,
C         lue seulement au-dessus de Mach MDCXB (effet transsonique,
C         sans objet en subsonique) : en dessous, l'increment est nul
C         et la sonde n'est pas ecrite
      IF (MACH .GT. MDCXB) THEN
         DCXB = INTE2D(TMACH, NM, ISATU, TABETA, NBA, IEXTR, TDCXB, NM,
     &                 MACH, ABS(BETA), IS)
         VALID_TAB_DCXB = DCXB
         ISAT = MAX(ISAT, IS)
         CX = CX + DCXB
      END IF
C
C     2. Propulsion : increment de CX fonction du Mach seul
      IF (IPROPU .EQ. 1) THEN
         DCXP = INTE1D(TMACHP, TDCXP, NP, MACH, ISATU, IS)
         VALID_TAB_DCXP = DCXP
         VALID_DSP_DCXP_NOM = DCXP
         DCXP = SFDCXP * DCXP
         VALID_DSP_DCXP = DCXP
         CX = CX + DCXP
         ISAT = MAX(ISAT, IS)
      END IF
C
C     3. Configuration : biais sur CX (apres la sonde, avant le
C        transport, qui le voit donc dans CM et CN)
      CX = CX + SBIACX
C
C     4. Gouvernes : increment de CM tabule en angles polaires
C        cos(alphaT) = cos(alpha) cos(beta)
C        phiA = atan2(sin(beta), sin(alpha) cos(beta))
C        (phiA vaut 0 a alphaT = 0, ou il n'est pas defini : la table
C        doit y etre independante de phiA)
      ARAD = ALPHA / DEG
      BRAD = BETA / DEG
      CALFT = MIN(1.0D0, MAX(-1.0D0, COS(ARAD) * COS(BRAD)))
      ALFT = ACOS(CALFT) * DEG
      PHIA = ATAN2(SIN(BRAD), SIN(ARAD) * COS(BRAD)) * DEG
      VG(1) = MACH
      VG(2) = ALFT
      VG(3) = PHIA
      VG(4) = DM
      VG(5) = DN
      DCMG = INTETX(5, NTDCMG, TXDCMG, 5, IEXG, TDCMG, VG, IS)
      VALID_TAB_DCMG = DCMG
      VALID_DSP_DCMG_NOM = DCMG
      DCMG = SFDCMG * DCMG
      VALID_DSP_DCMG = DCMG
      ISAT = MAX(ISAT, IS)
      CM = CM + DCMG
C
C     5. Transport des moments du point de reference au CDG :
C        M(G) = M(R) + (R - G) x F, adimensionne par LREF
      RX = (SXREF - XG) * ULREF
      RY = (SYREF - YG) * ULREF
      RZ = (SZREF - ZG) * ULREF
      CL = CL + RY * CZ - RZ * CY
      CM = CM + RZ * CX - RX * CZ
      CN = CN + RX * CY - RY * CX
C
      IERR = 0
      IF (ISAT .NE. 0) IERR = 2
      RETURN
      END
C
C----------------------------------------------------------------------
      LOGICAL FUNCTION CROISS(XT, N)
C
C     Vrai si XT(1..N) est strictement croissante et N >= 2.
C
      IMPLICIT NONE
      INTEGER N
      DOUBLE PRECISION XT(N)
      INTEGER K
C
      CROISS = N .GE. 2
      DO 10 K = 1, N - 1
         IF (XT(K+1) .LE. XT(K)) CROISS = .FALSE.
   10 CONTINUE
      RETURN
      END
C
C----------------------------------------------------------------------
      LOGICAL FUNCTION CROISL(TX, LDX, K, N)
C
C     Vrai si la ligne K de TX, TX(K,1..N), est strictement croissante
C     et N >= 2 (grille d'un parametre d'une table N/TX/T).
C
      IMPLICIT NONE
      INTEGER LDX, K, N
      DOUBLE PRECISION TX(LDX,*)
      INTEGER J
C
      CROISL = N .GE. 2
      DO 10 J = 1, N - 1
         IF (TX(K,J+1) .LE. TX(K,J)) CROISL = .FALSE.
   10 CONTINUE
      RETURN
      END

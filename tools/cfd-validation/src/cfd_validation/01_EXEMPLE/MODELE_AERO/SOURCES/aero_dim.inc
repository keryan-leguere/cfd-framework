C----------------------------------------------------------------------
C     AERO_DIM.INC -- dimensions et COMMON des tables du modele aero
C
C     Inclus par AERO (aero_modele.f) et le BLOCK DATA AERTBD
C     (aero_tables.f) : seule declaration du COMMON.
C
C     NM : points en Mach        NA : points en incidence (alpha)
C     NB : points en derapage    NP : points en Mach de la propulsion
C     NAR : points en incidence de TDCZR (radians)
C     NBA : points en |derapage| de TDCXB
C     NAM : points en Mach des derivees d'amortissement
C     Les tables des coefficients sont carrees : NM = NA = NB.
C     Table 5D des gouvernes au format N/TX/T (voir /AERTB5/ plus bas),
C     NMG x NAT x NPH x NDM x NDN, volontairement NON carree.
C----------------------------------------------------------------------
      INTEGER NM, NA, NB, NP
      PARAMETER (NM = 7, NA = 7, NB = 7, NP = 7)
      INTEGER NAR, NBA
      PARAMETER (NAR = 7, NBA = 7)
      INTEGER NAM
      PARAMETER (NAM = 5)
      INTEGER NMG, NAT, NPH, NDM, NDN, NXGMAX
      PARAMETER (NMG = 6, NAT = 5, NPH = 5, NDM = 7, NDN = 5)
C     NXGMAX : nombre de points du plus long parametre de TDCMG
      PARAMETER (NXGMAX = 7)
C
C     DCXB n'est lue qu'au-dessus de ce Mach (increment transsonique)
      DOUBLE PRECISION MDCXB
      PARAMETER (MDCXB = 0.8D0)
C
C     Consigne hors grille d'un axe (CHERCH) : saturation au bord, ou
C     extrapolation lineaire de la derniere maille
      INTEGER ISATU, IEXTR
      PARAMETER (ISATU = 0, IEXTR = 1)
C
C     Grilles (Mach, degres)
      DOUBLE PRECISION TMACH(NM), TALPHA(NA), TBETA(NB), TMACHP(NP)
C     Coefficients au point de reference, axes corps FRD
      DOUBLE PRECISION TCX(NM,NA), TCZ(NM,NA), TCM(NM,NA)
      DOUBLE PRECISION TCY(NM,NB), TCL(NM,NB), TCN(NM,NB)
C     Propulsion : increment de CX, fonction du Mach seul
      DOUBLE PRECISION TDCXP(NP)
C     Increment de CZ de la voilure : grille d'incidence en RADIANS
C     (table reprise d'un autre code ; AERCAL recoit ALPHA en degres)
      DOUBLE PRECISION TALFR(NAR), TDCZR(NM,NAR)
C     Increment de CX en derapage, tabule en |beta| (degres, >= 0)
      DOUBLE PRECISION TABETA(NBA), TDCXB(NM,NBA)
C     Derivees d'amortissement, fonction du Mach seul, par radian de
C     vitesse reduite (x LREF / (2 VIT)) : roulis (p), tangage (q et
C     alpha point), lacet (r et beta point)
      DOUBLE PRECISION TMACHA(NAM), TCLP(NAM), TCMQ(NAM), TCMAP(NAM)
      DOUBLE PRECISION TCNR(NAM), TCNBP(NAM)
C
      COMMON /AERTAB/ TMACH, TALPHA, TBETA, TMACHP,
     &                TCX, TCZ, TCM, TCY, TCL, TCN, TDCXP,
     &                TALFR, TDCZR, TABETA, TDCXB,
     &                TMACHA, TCLP, TCMQ, TCMAP, TCNR, TCNBP
C
C     Gouvernes : increment de CM, table 5D au format N/TX/T
C       NTDCMG(K)    nombre de points du parametre K, dans l'ordre
C                    (1) Mach, (2) alphaT, (3) phiA, (4) DM, (5) DN
C       TXDCMG(K,J)  J-ieme point du parametre K (Mach, degres),
C                    J = 1..NTDCMG(K) ; au-dela, inutilise
C       TDCMG(...)   les valeurs, aux dimensions exactes, premier
C                    indice selon le parametre 1
C     Lue par INTETX (aero_interp.f).
      INTEGER NTDCMG(5)
      DOUBLE PRECISION TXDCMG(5,NXGMAX)
      DOUBLE PRECISION TDCMG(NMG,NAT,NPH,NDM,NDN)
      COMMON /AERTB5/ TXDCMG, TDCMG, NTDCMG

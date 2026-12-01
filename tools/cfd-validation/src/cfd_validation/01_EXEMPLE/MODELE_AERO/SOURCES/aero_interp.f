C----------------------------------------------------------------------
C     AERO_INTERP.F -- interpolation lineaire 1D, bilineaire 2D et
C     multilineaire ND (table au format N/TX/T), avec une consigne
C     hors grille PAR AXE :
C
C       IEXT = ISATU (0) : saturation, la valeur au bord de la grille ;
C       IEXT = IEXTR (1) : extrapolation lineaire, prolongement de la
C                          derniere maille (poids T < 0 ou T > 1).
C
C     Dans les deux cas, un point hors grille leve ISAT = 1 (IERR = 2
C     dans AERCAL) : le calcul se fait, l'appelant est prevenu.
C
C     Forme (1-T)*V(I) + T*V(I+1) : sur un noeud (T = 0 ou T = 1) le
C     resultat est la valeur de la table au bit pres ; hors grille, la
C     meme formule extrapole.
C----------------------------------------------------------------------
      SUBROUTINE CHERCH(XT, N, X, IEXT, I, T, ISAT)
C
C     Cherche I dans [1, N-1] et le poids T tels que
C     X = (1-T)*XT(I) + T*XT(I+1). Dans la grille, T est dans [0, 1].
C     Hors grille, I est la maille du bord et T vaut 0 ou 1 (IEXT =
C     ISATU) ou sort de [0, 1] (IEXT = IEXTR).
C     XT strictement croissante (verifie par AERINI), N >= 2.
C
      IMPLICIT NONE
      INTEGER N, IEXT, I, ISAT
      DOUBLE PRECISION XT(N), X, T
      INTEGER K
C
      ISAT = 0
      IF (X .LT. XT(1)) THEN
         ISAT = 1
         I = 1
         IF (IEXT .EQ. 1) THEN
            T = (X - XT(1)) / (XT(2) - XT(1))
         ELSE
            T = 0.0D0
         END IF
         RETURN
      END IF
      IF (X .GE. XT(N)) THEN
         I = N - 1
         T = 1.0D0
         IF (X .GT. XT(N)) THEN
            ISAT = 1
            IF (IEXT .EQ. 1) T = (X - XT(N-1)) / (XT(N) - XT(N-1))
         END IF
         RETURN
      END IF
      DO 10 K = 1, N - 1
         IF (X .LT. XT(K+1)) THEN
            I = K
            GO TO 20
         END IF
   10 CONTINUE
      I = N - 1
   20 CONTINUE
      T = (X - XT(I)) / (XT(I+1) - XT(I))
      RETURN
      END
C
C----------------------------------------------------------------------
      DOUBLE PRECISION FUNCTION INTE1D(XT, VT, N, X, IEXT, ISAT)
C
C     Interpolation lineaire de VT(XT) en X ; IEXT : consigne hors grille.
C
      IMPLICIT NONE
      INTEGER N, IEXT, ISAT
      DOUBLE PRECISION XT(N), VT(N), X
      INTEGER I
      DOUBLE PRECISION T
C
      CALL CHERCH(XT, N, X, IEXT, I, T, ISAT)
      INTE1D = (1.0D0 - T) * VT(I) + T * VT(I+1)
      RETURN
      END
C
C----------------------------------------------------------------------
      DOUBLE PRECISION FUNCTION INTE2D(XT, NX, IEX, YT, NY, IEY,
     &                                 TAB, LD, X, Y, ISAT)
C
C     Interpolation bilineaire de TAB(XT, YT) en (X, Y).
C     TAB(LD, *) : premier indice selon XT, second selon YT.
C     IEX, IEY : consigne hors grille de chaque axe.
C
      IMPLICIT NONE
      INTEGER NX, IEX, NY, IEY, LD, ISAT
      DOUBLE PRECISION XT(NX), YT(NY), TAB(LD,*), X, Y
      INTEGER I, J, ISX, ISY
      DOUBLE PRECISION T, U
C
      CALL CHERCH(XT, NX, X, IEX, I, T, ISX)
      CALL CHERCH(YT, NY, Y, IEY, J, U, ISY)
      ISAT = MAX(ISX, ISY)
      INTE2D = (1.0D0 - T) * (1.0D0 - U) * TAB(I,   J)
     &       +          T  * (1.0D0 - U) * TAB(I+1, J)
     &       + (1.0D0 - T) *          U  * TAB(I,   J+1)
     &       +          T  *          U  * TAB(I+1, J+1)
      RETURN
      END
C
C----------------------------------------------------------------------
      DOUBLE PRECISION FUNCTION INTETX(ND, NT, TX, LDX, IEXT, TAB, V,
     &                                 ISAT)
C
C     Interpolation multilineaire d'une table au format N/TX/T :
C
C       NT(K)      nombre de points du parametre K, K = 1..ND
C       TX(K,J)    J-ieme point du parametre K, TX declare TX(LDX,*)
C                  (LDX >= ND : premier indice = le parametre)
C       TAB(...)   les valeurs, aux dimensions exactes NT(1) x ...
C                  x NT(ND), premier indice le plus rapide
C
C     au point V(1..ND), ND <= NDMAX. Somme sur les 2**ND coins de la
C     maille, chaque coin pese le produit des poids (1-T) ou T de ses
C     axes : sur un noeud, valeur de la table au bit pres.
C     IEXT(1..ND) : consigne hors grille de chaque axe (CHERCH).
C
C     Les points d'un parametre sont espaces de LDX en memoire : ils
C     sont recopies dans XK avant CHERCH. TAB est vu en 1D et indexe a
C     la main (F77 n'admet pas NT(K) dans une borne de dimension).
C
      IMPLICIT NONE
      INTEGER NDMAX, NXMAX
      PARAMETER (NDMAX = 6, NXMAX = 64)
      INTEGER ND, NT(ND), LDX, IEXT(ND), ISAT
      DOUBLE PRECISION TX(LDX,*), TAB(*), V(ND)
      INTEGER IB(NDMAX), IS, K, D, J, IPAS, L
      DOUBLE PRECISION T(NDMAX), XK(NXMAX), P, S
C
      ISAT = 0
      DO 20 D = 1, ND
         DO 10 J = 1, NT(D)
            XK(J) = TX(D, J)
   10    CONTINUE
         CALL CHERCH(XK, NT(D), V(D), IEXT(D), IB(D), T(D), IS)
         ISAT = MAX(ISAT, IS)
   20 CONTINUE
C
      S = 0.0D0
      DO 40 K = 0, 2**ND - 1
         P = 1.0D0
         L = 1
         IPAS = 1
         DO 30 D = 1, ND
            IF (MOD(K / 2**(D-1), 2) .EQ. 1) THEN
               L = L + IB(D) * IPAS
               P = P * T(D)
            ELSE
               L = L + (IB(D) - 1) * IPAS
               P = P * (1.0D0 - T(D))
            END IF
            IPAS = IPAS * NT(D)
   30    CONTINUE
         S = S + P * TAB(L)
   40 CONTINUE
      INTETX = S
      RETURN
      END
